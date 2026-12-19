"""계약의 업무 규칙. 기획서 §3.1.5(상가 부가세), §3.1.6(전세·만기), §5.4.

앞부분은 DB 없이 도는 순수 규칙(테스트: tests/test_lease_rules.py), 뒷부분은 DB를 다루는
작업이다. 규칙을 어기면 services/errors.py 의 예외를 던진다.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import ensure_exists
from app.models import Building, Charge, Lease, PaymentAllocation, Tenant, Unit
from app.models.enums import BuildingType, LeaseStatus, LeaseType, VatMode
from app.schemas.lease import JEONSE_TERMS_ERROR, ExpiringLease, LeaseCreate
from app.services.deposits import clear_for_lease_delete, deposit_totals, transfer_on_renewal
from app.services.errors import InvalidError, NotFoundError
from app.services.locks import lock_lease

# (금액 필드, 부가세 설정 필드, 화면에 쓰는 이름)
VAT_ITEMS = (
    ("monthly_rent", "rent_vat_mode", "월세"),
    ("maintenance_fee", "maintenance_vat_mode", "관리비"),
)


# ---------------------------------------------------------------------------
# 순수 규칙
# ---------------------------------------------------------------------------


def billable_amount(field: str, amount: int, lease_type: LeaseType) -> int:
    """청구가 실제로 생기는 금액. 전세는 월세 청구가 없다(§3.1.6)."""
    if field == "monthly_rent" and lease_type is LeaseType.JEONSE:
        return 0
    return amount


def resolve_vat_mode(
    chosen: VatMode | None, *, amount: int, building_type: BuildingType, label: str
) -> VatMode:
    """등록할 때 한 항목의 부가세 설정을 정한다(§3.1.5).

    상가 건물은 기본값을 두지 않는다. 금액이 있는 항목은 임대인이 반드시 골라야 한다.
    기본값을 '별도'로 켜 두면 간이과세 임대인의 청구가 10% 부풀어 자동으로 생긴다.
    그 밖의 건물은 NONE 이 기본이고 임대인이 바꿀 수 있다.
    """
    if chosen is not None:
        return chosen
    if building_type is BuildingType.COMMERCIAL and amount > 0:
        raise InvalidError(
            f"상가 계약은 {label}의 부가세 설정(NONE / EXCLUSIVE / INCLUSIVE)을 골라야 합니다."
        )
    return VatMode.NONE


def resolve_vat_modes(values: dict[str, Any], building_type: BuildingType) -> dict[str, VatMode]:
    """등록 값(values)에서 월세·관리비 부가세 설정을 정해 {필드: 설정}으로 돌려준다."""
    return {
        mode_field: resolve_vat_mode(
            values.get(mode_field),
            amount=billable_amount(amount_field, values[amount_field], values["lease_type"]),
            building_type=building_type,
            label=label,
        )
        for amount_field, mode_field, label in VAT_ITEMS
    }


def vat_amounts(lease: Lease) -> dict[str, int]:
    """부가세 설정이 걸린 금액 필드들의 현재 값({필드: 금액})."""
    return {amount_field: getattr(lease, amount_field) for amount_field, _, _ in VAT_ITEMS}


def check_vat_choice_on_update(
    current: dict[str, int], changes: dict[str, Any], building_type: BuildingType
) -> None:
    """수정할 때, 상가 계약의 0원이던 항목을 처음 채우면 부가세 설정도 함께 받아야 한다.

    등록할 때 0원 항목은 고르지 않아도 NONE 으로 저장되므로, 그 NONE 은 임대인의 선택이
    아니다. current 는 수정 전 금액(vat_amounts).
    """
    if building_type is not BuildingType.COMMERCIAL:
        return
    for amount_field, mode_field, label in VAT_ITEMS:
        newly_set = current[amount_field] == 0 and changes.get(amount_field, 0) > 0
        if newly_set and mode_field not in changes:
            raise InvalidError(
                f"상가 계약의 {label}를 처음 넣을 때는 부가세 설정({mode_field})을 "
                "함께 골라야 합니다."
            )


def check_merged_terms(lease: Lease) -> None:
    """수정 내용을 합친 계약이 규칙을 지키는지 본다.

    날짜는 둘 중 하나만 보내도 순서가 깨질 수 있고, 스키마 검사는 보내지 않은 값을
    모르므로 합친 결과로 다시 본다. 전세에 월세를 넣거나 보증금을 0원으로 만들 수 없다.
    전세↔월세 전환은 갱신으로 한다(§3.1.6).
    """
    if lease.end_date < lease.start_date:
        raise InvalidError("종료일이 시작일보다 빠를 수 없습니다.")
    if lease.lease_type is LeaseType.JEONSE and (lease.monthly_rent != 0 or lease.deposit <= 0):
        raise InvalidError(JEONSE_TERMS_ERROR)


@dataclass(frozen=True)
class ExpiryStatus:
    days_left: int  # 오늘부터 만기일까지. 지났으면 음수
    outstanding: bool  # 끝났는데 돌려줄 보증금이 남았다
    listed: bool  # 만기 목록에 넣는다


def expiry_status(
    status: LeaseStatus, end_date: date, held: int, *, today: date, within_days: int
) -> ExpiryStatus:
    """만기 목록에 넣을지 정한다(§3.1.6).

    넣는 계약:
      - 진행 중(ACTIVE)이고 만기가 within_days 안에 있거나 이미 지난 계약
      - 끝났거나(ENDED·CANCELLED) 만기가 지났는데 보유 보증금이 남은 계약
    """
    days_left = (end_date - today).days
    finished = status in (LeaseStatus.ENDED, LeaseStatus.CANCELLED) or days_left < 0
    outstanding = finished and held > 0
    upcoming = status is LeaseStatus.ACTIVE and days_left <= within_days
    return ExpiryStatus(days_left, outstanding, upcoming or outstanding)


# ---------------------------------------------------------------------------
# 등록·수정·삭제 (커밋은 라우터가 integrity_guard 안에서 한다)
# ---------------------------------------------------------------------------


async def create_lease(session: AsyncSession, owner_id: uuid.UUID, payload: LeaseCreate) -> Lease:
    """계약을 만든다(flush 까지). previous_lease_id 가 있으면 갱신이다.

    갱신이면 이전 계약을 잠그고, 그 보유 보증금을 새 계약으로 넘기는 기록을 짝으로
    만든다(§3.1.6). 실제로 오간 차액(증액분·감액 반환)은 보증금 기록으로 따로 넣는다.
    """
    building_type = await building_type_of_unit(session, owner_id, payload.unit_id)
    await ensure_exists(
        session, Tenant, payload.tenant_id, owner_id, detail="임차인을 찾을 수 없습니다."
    )
    previous: Lease | None = None
    if payload.previous_lease_id is not None:
        previous = await lock_lease(
            session, owner_id, payload.previous_lease_id, not_found="이전 계약을 찾을 수 없습니다."
        )

    values = payload.model_dump()
    values.update(resolve_vat_modes(values, building_type))
    lease = Lease(**values, owner_id=owner_id)
    session.add(lease)
    await session.flush()

    if previous is not None:
        await transfer_on_renewal(
            session, owner_id, previous=previous, new=lease, on=lease.start_date
        )
    return lease


async def update_lease(
    session: AsyncSession, owner_id: uuid.UUID, lease: Lease, changes: dict[str, Any]
) -> None:
    """계약에 수정 내용을 적용한다. 호실·임차인·계약 유형은 스키마에서 이미 막았다.

    취소(CANCELLED)로 바뀌면 배분 없는 청구를 함께 취소한다(D-035).
    """
    was_cancelled = lease.status == LeaseStatus.CANCELLED
    # 계약이 있으면 호실도 있다(복합 FK). 404 는 나지 않는다.
    building_type = await building_type_of_unit(session, owner_id, lease.unit_id)
    check_vat_choice_on_update(vat_amounts(lease), changes, building_type)

    for field, value in changes.items():
        setattr(lease, field, value)
    check_merged_terms(lease)

    if lease.status == LeaseStatus.CANCELLED and not was_cancelled:
        await cancel_unpaid_charges(session, owner_id, lease.id)


async def prepare_lease_delete(session: AsyncSession, owner_id: uuid.UUID, lease: Lease) -> None:
    """계약을 지울 수 있게 딸린 행을 정리한다. 이어서 라우터가 계약을 지우고 커밋한다.

    취소하지 않은 보증금 기록이 있으면 거부한다. 배분 이력이 있는 청구는 남으므로,
    커밋할 때 charges -> leases RESTRICT 가 삭제를 막는다(409).
    """
    await clear_for_lease_delete(session, owner_id, lease.id)
    await delete_untouched_charges(session, owner_id, lease.id)


# ---------------------------------------------------------------------------
# 조회와 보조 DB 작업
# ---------------------------------------------------------------------------


async def building_type_of_unit(
    session: AsyncSession, owner_id: uuid.UUID, unit_id: uuid.UUID
) -> BuildingType:
    """호실이 속한 건물의 유형. 호실이 없거나 남의 것이면 NotFoundError."""
    building_type = await session.scalar(
        select(Building.type)
        .join(Unit, Unit.building_id == Building.id)
        .where(Unit.id == unit_id, Unit.owner_id == owner_id)
    )
    if building_type is None:
        raise NotFoundError("호실을 찾을 수 없습니다.")
    return building_type


async def expiring_leases(
    session: AsyncSession, owner_id: uuid.UUID, *, today: date, within_days: int
) -> list[ExpiringLease]:
    """계약 만기 목록. 만기가 가까운 순이다. 초안(DRAFT)은 넣지 않는다."""
    rows = (
        await session.execute(
            select(Lease, Unit.label, Building.id, Building.name, Tenant.name)
            .join(Unit, Unit.id == Lease.unit_id)
            .join(Building, Building.id == Unit.building_id)
            .join(Tenant, Tenant.id == Lease.tenant_id)
            .where(Lease.owner_id == owner_id, Lease.status != LeaseStatus.DRAFT)
            .order_by(Lease.end_date)
        )
    ).all()
    totals = await deposit_totals(session, owner_id, [row[0].id for row in rows])

    result: list[ExpiringLease] = []
    for lease, unit_label, building_id, building_name, tenant_name in rows:
        held = totals[lease.id].held
        expiry = expiry_status(
            lease.status, lease.end_date, held, today=today, within_days=within_days
        )
        if not expiry.listed:
            continue
        result.append(
            ExpiringLease(
                lease_id=lease.id,
                lease_type=lease.lease_type,
                status=lease.status,
                end_date=lease.end_date,
                days_left=expiry.days_left,
                deposit=lease.deposit,
                held_deposit=held,
                deposit_mismatch=held != lease.deposit,
                deposit_outstanding=expiry.outstanding,
                unit_id=lease.unit_id,
                unit_label=unit_label,
                building_id=building_id,
                building_name=building_name,
                tenant_id=lease.tenant_id,
                tenant_name=tenant_name,
            )
        )
    return result


async def cancel_unpaid_charges(
    session: AsyncSession, owner_id: uuid.UUID, lease_id: uuid.UUID
) -> None:
    """계약이 취소되면 자동 생성된 청구가 미수로 남지 않게 함께 취소한다(D-035).

    유효한 배분이 남은 청구는 건드리지 않는다. 받은 돈이 걸려 있으므로 사용자가
    배분을 먼저 정리해야 한다.
    """
    active_allocation = exists().where(
        PaymentAllocation.owner_id == owner_id,
        PaymentAllocation.charge_id == Charge.id,
        PaymentAllocation.reversed_at.is_(None),
    )
    await session.execute(
        update(Charge)
        .where(
            Charge.owner_id == owner_id,
            Charge.lease_id == lease_id,
            Charge.canceled_at.is_(None),
            ~active_allocation,
        )
        .values(canceled_at=datetime.now(UTC), canceled_reason="계약 취소에 따른 자동 취소")
        .execution_options(synchronize_session=False)
    )


async def delete_untouched_charges(
    session: AsyncSession, owner_id: uuid.UUID, lease_id: uuid.UUID
) -> None:
    """배분 이력(취소된 것 포함)이 한 번도 없는 청구를 지운다.

    청구는 조회할 때 자동으로 생기므로(§3.1.1), 잘못 등록한 계약도 이미 청구를 갖고
    있을 수 있다. 배분 이력이 없는 청구는 계약에서 파생된 값일 뿐이다. 이력이 있는 청구는
    남고, charges -> leases RESTRICT 가 계약 삭제를 막는다.
    """
    ever_allocated = exists().where(
        PaymentAllocation.owner_id == owner_id,
        PaymentAllocation.charge_id == Charge.id,
    )
    await session.execute(
        delete(Charge).where(
            Charge.owner_id == owner_id,
            Charge.lease_id == lease_id,
            ~ever_allocated,
        )
    )
