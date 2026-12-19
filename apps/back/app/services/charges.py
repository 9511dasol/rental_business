"""청구 자동 생성과 배분 합계 조회. DB를 다루는 쪽이며, 금액 계산은 billing_rules 에 맡긴다.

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
from datetime import date
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Charge, Lease, PaymentAllocation
from app.models.enums import LeaseStatus
from app.services.billing_rules import month_bounds, month_of, months_between, plan_charges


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
