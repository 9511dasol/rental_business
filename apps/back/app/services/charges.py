"""청구: 자동 생성, 조회, 금액 수정·취소, 배분 합계. 금액 계산은 billing_rules 에 맡긴다.

수정·취소 규칙(기획서 §3.1.1, §8.3):
    - 금액은 유효한 배분 합계보다 낮출 수 없다. 취소된 청구의 금액은 바꿀 수 없다.
    - 유효한 배분이 남은 청구는 취소할 수 없다. 배분을 먼저 취소해야 잔액이 정리된다.
    - 삭제는 없다. 수납 이력이 걸린 금액 기록이 조용히 사라지면 안 되기 때문이다.

자동 생성 방식(기획서 §3.1.1, 2026-12-18 확정):
    별도 스케줄러 없이, 청구 목록을 조회할 때 '이번 달까지 빠진 청구'를 채운다.
    (lease_id, billing_month, type) 유니크 제약과 ON CONFLICT DO NOTHING 으로
    몇 번을 다시 돌려도, 동시에 돌아도 금액이 늘지 않는다.

생성 범위:
    - 상태가 ACTIVE 인 계약만.
    - 이번 달(Asia/Seoul)까지만 만든다. 미래 달을 미리 만들면 그 사이 계약 조건이
      바뀌었을 때 이미 만든 청구와 어긋난다.
    - 계약을 **앱에 등록한 달**보다 이전 달은 만들지 않는다. 2년 전에 시작한 기존 계약을
      등록하는 순간 24개월 치 '연체'가 쏟아지면 안 된다. 등록 이전의 미납은 엑셀 일괄
      등록의 이월 청구로 넣는다(기획서 §5.7).
    - 계약의 부가세 설정이나 금액을 바꾸면 그 뒤에 생기는 청구부터 적용된다. 이미 만든
      청구는 바꾸지 않는다(§3.1.5).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Row, Select, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Building, Charge, Lease, PaymentAllocation, Tenant, Unit
from app.models.enums import LeaseStatus
from app.schemas.billing import AllocationRead, ChargeDetail, ChargeRead
from app.services.billing_rules import (
    ChargeState,
    charge_status,
    month_bounds,
    month_of,
    months_between,
    plan_charges,
    resplit_vat,
)
from app.services.errors import ConflictError, NotFoundError
from app.services.locks import CHARGE_NOT_FOUND, lock_charge

# ---------------------------------------------------------------------------
# 순수 규칙
# ---------------------------------------------------------------------------


def check_new_amount(new_amount: int, allocated: int) -> None:
    """금액은 유효한 배분 합계보다 낮출 수 없다."""
    if new_amount < allocated:
        raise ConflictError(f"이미 {allocated:,}원이 배분되어 있어 그보다 낮출 수 없습니다.")


def check_no_allocation(allocated: int) -> None:
    """유효한 배분이 남은 청구는 취소할 수 없다."""
    if allocated > 0:
        raise ConflictError(f"배분된 수납 {allocated:,}원이 있습니다. 배분을 먼저 취소하세요.")


def filter_by_derived(
    charges: list[ChargeRead], *, state: ChargeState | None, overdue: bool | None
) -> list[ChargeRead]:
    """상태·연체로 거른다. 둘 다 저장하지 않는 산출값이라 SQL 이 아니라 여기서 거른다(D-019)."""
    if state is not None:
        charges = [c for c in charges if c.state is state]
    if overdue is not None:
        charges = [c for c in charges if c.overdue is overdue]
    return charges


# ---------------------------------------------------------------------------
# 자동 생성
# ---------------------------------------------------------------------------


async def ensure_charges(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    today: date,
    tz_name: str,
) -> int:
    """이번 달까지 빠진 청구를 만든다. 새로 만든 건수를 돌려준다."""
    through_month = month_of(today)
    _, through_last_day = month_bounds(through_month)
    tz = ZoneInfo(tz_name)

    leases = (
        await session.scalars(
            select(Lease).where(
                Lease.owner_id == owner_id,
                Lease.status == LeaseStatus.ACTIVE,
                Lease.start_date <= through_last_day,
            )
        )
    ).all()
    if not leases:
        return 0

    existing = {
        (lease_id, month, charge_type)
        for lease_id, month, charge_type in (
            await session.execute(
                select(Charge.lease_id, Charge.billing_month, Charge.type).where(
                    Charge.owner_id == owner_id,
                    Charge.lease_id.in_([lease.id for lease in leases]),
                )
            )
        ).all()
    }

    rows: list[dict] = []
    for lease in leases:
        registered_month = month_of(lease.created_at.astimezone(tz).date())
        first = max(month_of(lease.start_date), registered_month)
        last = min(month_of(lease.end_date), through_month)
        for month in months_between(first, last):
            for planned in plan_charges(
                month=month,
                start_date=lease.start_date,
                end_date=lease.end_date,
                payment_day=lease.payment_day,
                monthly_rent=lease.monthly_rent,
                maintenance_fee=lease.maintenance_fee,
                lease_type=lease.lease_type,
                rent_vat_mode=lease.rent_vat_mode,
                maintenance_vat_mode=lease.maintenance_vat_mode,
            ):
                if (lease.id, month, planned.type) in existing:
                    continue
                rows.append(
                    {
                        # 다중 행 INSERT 에서는 Python 쪽 기본값에 기대지 않고 직접 채운다.
                        "id": uuid.uuid7(),
                        "owner_id": owner_id,
                        "lease_id": lease.id,
                        "billing_month": month,
                        "type": planned.type,
                        "amount": planned.amount,
                        "vat_amount": planned.vat_amount,
                        "vat_mode": planned.vat_mode,
                        "due_date": planned.due_date,
                        "is_prorated": planned.is_prorated,
                    }
                )

    if not rows:
        return 0

    # 다른 요청이 같은 순간에 같은 청구를 만들었으면 조용히 건너뛴다.
    stmt = (
        insert(Charge)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["lease_id", "billing_month", "type"])
        .returning(Charge.id)
    )
    inserted = (await session.execute(stmt)).scalars().all()
    return len(inserted)


# ---------------------------------------------------------------------------
# 배분 합계
# ---------------------------------------------------------------------------


async def allocated_totals(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    charge_ids: Iterable[uuid.UUID] = (),
    receipt_ids: Iterable[uuid.UUID] = (),
) -> dict[uuid.UUID, int]:
    """유효한 배분(reversed_at 없음)의 합계. charge_ids 또는 receipt_ids 중 하나만 준다."""
    charge_ids, receipt_ids = list(charge_ids), list(receipt_ids)
    if bool(charge_ids) == bool(receipt_ids):
        raise ValueError("charge_ids 와 receipt_ids 중 정확히 하나를 주어야 합니다.")

    key = PaymentAllocation.charge_id if charge_ids else PaymentAllocation.receipt_id
    ids = charge_ids or receipt_ids
    rows = await session.execute(
        select(key, func.sum(PaymentAllocation.amount))
        .where(
            PaymentAllocation.owner_id == owner_id,
            PaymentAllocation.reversed_at.is_(None),
            key.in_(ids),
        )
        .group_by(key)
    )
    totals = {entity_id: 0 for entity_id in ids}
    totals.update({entity_id: int(total) for entity_id, total in rows.all()})
    return totals


# ---------------------------------------------------------------------------
# 조회
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChargeFilters:
    month: str | None = None
    building_id: uuid.UUID | None = None
    lease_id: uuid.UUID | None = None
    state: ChargeState | None = None
    overdue: bool | None = None
    include_canceled: bool = False


def _with_context(owner_id: uuid.UUID) -> Select:
    """청구 + 호실·건물·임차인 이름 + 유효 배분 합계."""
    allocated = (
        select(
            PaymentAllocation.charge_id,
            func.sum(PaymentAllocation.amount).label("allocated"),
        )
        .where(
            PaymentAllocation.owner_id == owner_id,
            PaymentAllocation.reversed_at.is_(None),
        )
        .group_by(PaymentAllocation.charge_id)
        .subquery()
    )
    return (
        select(
            Charge,
            func.coalesce(allocated.c.allocated, 0),
            Unit.id,
            Unit.label,
            Building.id,
            Building.name,
            Tenant.id,
            Tenant.name,
        )
        .join(Lease, Lease.id == Charge.lease_id)
        .join(Unit, Unit.id == Lease.unit_id)
        .join(Building, Building.id == Unit.building_id)
        .join(Tenant, Tenant.id == Lease.tenant_id)
        .outerjoin(allocated, allocated.c.charge_id == Charge.id)
        .where(Charge.owner_id == owner_id)
    )


def _to_read(row: Row[Any], today: date) -> ChargeRead:
    charge, allocated, unit_id, unit_label, building_id, building_name, tenant_id, tenant_name = row
    derived = charge_status(
        amount=charge.amount,
        allocated=int(allocated),
        due=charge.due_date,
        canceled=charge.canceled_at is not None,
        today=today,
    )
    return ChargeRead(
        id=charge.id,
        lease_id=charge.lease_id,
        billing_month=charge.billing_month,
        type=charge.type,
        amount=charge.amount,
        supply_amount=charge.amount - charge.vat_amount,
        vat_amount=charge.vat_amount,
        vat_mode=charge.vat_mode,
        due_date=charge.due_date,
        is_prorated=charge.is_prorated,
        canceled_at=charge.canceled_at,
        canceled_reason=charge.canceled_reason,
        memo=charge.memo,
        created_at=charge.created_at,
        updated_at=charge.updated_at,
        allocated_amount=derived.allocated,
        balance=derived.balance,
        state=derived.state,
        overdue=derived.overdue,
        unit_id=unit_id,
        unit_label=unit_label,
        building_id=building_id,
        building_name=building_name,
        tenant_id=tenant_id,
        tenant_name=tenant_name,
    )


async def list_charges(
    session: AsyncSession,
    owner_id: uuid.UUID,
    filters: ChargeFilters,
    *,
    today: date,
    tz_name: str,
) -> list[ChargeRead]:
    """청구 목록. 이번 달까지 빠진 청구를 먼저 채운다. 최근 달, 건물, 호실 순."""
    await ensure_charges(session, owner_id, today=today, tz_name=tz_name)

    stmt = _with_context(owner_id).order_by(
        Charge.billing_month.desc(), Building.name, Unit.label, Charge.type
    )
    if filters.month is not None:
        stmt = stmt.where(Charge.billing_month == filters.month)
    if filters.building_id is not None:
        stmt = stmt.where(Building.id == filters.building_id)
    if filters.lease_id is not None:
        stmt = stmt.where(Charge.lease_id == filters.lease_id)
    if not filters.include_canceled and filters.state is not ChargeState.CANCELED:
        stmt = stmt.where(Charge.canceled_at.is_(None))

    charges = [_to_read(row, today) for row in (await session.execute(stmt)).all()]
    return filter_by_derived(charges, state=filters.state, overdue=filters.overdue)


async def charge_detail(
    session: AsyncSession, owner_id: uuid.UUID, charge_id: uuid.UUID, *, today: date
) -> ChargeDetail:
    """청구 한 건과 배분 이력(취소된 배분 포함)."""
    row = (await session.execute(_with_context(owner_id).where(Charge.id == charge_id))).first()
    if row is None:
        raise NotFoundError(CHARGE_NOT_FOUND)
    allocations = (
        await session.scalars(
            select(PaymentAllocation)
            .where(
                PaymentAllocation.owner_id == owner_id,
                PaymentAllocation.charge_id == charge_id,
            )
            .order_by(PaymentAllocation.created_at)
        )
    ).all()
    return ChargeDetail(
        **_to_read(row, today).model_dump(),
        allocations=[AllocationRead.model_validate(a) for a in allocations],
    )


# ---------------------------------------------------------------------------
# 수정·취소
# ---------------------------------------------------------------------------


async def _allocated_to(session: AsyncSession, owner_id: uuid.UUID, charge: Charge) -> int:
    return (await allocated_totals(session, owner_id, charge_ids=[charge.id]))[charge.id]


async def update_charge(
    session: AsyncSession, owner_id: uuid.UUID, charge_id: uuid.UUID, changes: dict[str, Any]
) -> None:
    """금액·메모를 고친다. 금액을 바꾸면 만들 때의 방식으로 부가세를 다시 나눈다(§3.1.5).

    행을 잠근다. 금액을 낮추는 사이에 다른 요청이 배분을 추가하면 검사가 무의미해진다.
    """
    charge = await lock_charge(session, owner_id, charge_id)
    if "amount" in changes:
        if charge.canceled_at is not None:
            raise ConflictError("취소된 청구의 금액은 바꿀 수 없습니다.")
        check_new_amount(changes["amount"], await _allocated_to(session, owner_id, charge))

    for field, value in changes.items():
        setattr(charge, field, value)
    if "amount" in changes:
        charge.vat_amount = resplit_vat(charge.amount, charge.vat_mode).vat
    await session.flush()


async def cancel_charge(
    session: AsyncSession, owner_id: uuid.UUID, charge_id: uuid.UUID, reason: str
) -> None:
    """청구 취소. 행은 지우지 않는다."""
    charge = await lock_charge(session, owner_id, charge_id)
    if charge.canceled_at is not None:
        raise ConflictError("이미 취소된 청구입니다.")
    check_no_allocation(await _allocated_to(session, owner_id, charge))
    charge.canceled_at = datetime.now(UTC)
    charge.canceled_reason = reason
    await session.flush()
