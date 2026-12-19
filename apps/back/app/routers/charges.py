"""청구 조회·수정·취소. 기획서 §3.1, §5.5.

청구는 사용자가 만들지 않는다. 목록을 조회할 때 이번 달까지 빠진 청구가 자동으로
생긴다(app/services/charges.py). 그래서 생성 엔드포인트가 없다.

삭제도 없다. 잘못된 청구는 사유를 남기고 취소한다. 수납 이력이 걸린 금액 기록이
조용히 사라지면 안 되기 때문이다(§8.3).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import Select, func, select

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.security import CurrentUserId
from app.models import Building, Charge, Lease, PaymentAllocation, Tenant, Unit
from app.schemas.billing import (
    AllocationRead,
    ChargeDetail,
    ChargeRead,
    ChargeUpdate,
    ReasonIn,
)
from app.services.billing_rules import (
    MONTH_PATTERN,
    ChargeState,
    charge_status,
    resplit_vat,
    today_in,
)
from app.services.charges import allocated_totals, ensure_charges

router = APIRouter(prefix="/charges", tags=["charges"])

NOT_FOUND = "청구를 찾을 수 없습니다."
MonthQuery = Annotated[
    str | None, Query(pattern=MONTH_PATTERN.pattern, description="청구 월 'YYYY-MM'")
]


def _today() -> date:
    return today_in(get_settings().app_timezone)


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


def _to_read(row, today: date) -> ChargeRead:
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


async def _detail(session, owner_id: uuid.UUID, charge_id: uuid.UUID) -> ChargeDetail:
    row = (await session.execute(_with_context(owner_id).where(Charge.id == charge_id))).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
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
        **_to_read(row, _today()).model_dump(),
        allocations=[AllocationRead.model_validate(a) for a in allocations],
    )


@router.get("", response_model=list[ChargeRead])
async def list_charges(
    session: SessionDep,
    owner_id: CurrentUserId,
    month: MonthQuery = None,
    building_id: Annotated[uuid.UUID | None, Query()] = None,
    lease_id: Annotated[uuid.UUID | None, Query()] = None,
    state: Annotated[ChargeState | None, Query(description="산출 상태 필터")] = None,
    overdue: Annotated[bool | None, Query(description="true면 연체만")] = None,
    include_canceled: Annotated[bool, Query()] = False,
) -> list[ChargeRead]:
    """청구 목록. 호출할 때마다 이번 달까지 빠진 청구를 먼저 채운다.

    month 를 비우면 전체 기간이다. 미수·연체 목록은 `?overdue=true` 처럼 월 없이 본다.
    """
    today = _today()
    await ensure_charges(session, owner_id, today=today, tz_name=get_settings().app_timezone)

    stmt = _with_context(owner_id).order_by(
        Charge.billing_month.desc(), Building.name, Unit.label, Charge.type
    )
    if month is not None:
        stmt = stmt.where(Charge.billing_month == month)
    if building_id is not None:
        stmt = stmt.where(Building.id == building_id)
    if lease_id is not None:
        stmt = stmt.where(Charge.lease_id == lease_id)
    if not include_canceled and state is not ChargeState.CANCELED:
        stmt = stmt.where(Charge.canceled_at.is_(None))

    # 상태는 저장하지 않는 산출값이라 SQL이 아니라 여기서 거른다(D-019).
    charges = [_to_read(row, today) for row in (await session.execute(stmt)).all()]
    if state is not None:
        charges = [c for c in charges if c.state is state]
    if overdue is not None:
        charges = [c for c in charges if c.overdue is overdue]
    return charges


@router.get("/{charge_id}", response_model=ChargeDetail)
async def get_charge(
    charge_id: uuid.UUID, session: SessionDep, owner_id: CurrentUserId
) -> ChargeDetail:
    return await _detail(session, owner_id, charge_id)


@router.patch("/{charge_id}", response_model=ChargeDetail)
async def update_charge(
    charge_id: uuid.UUID,
    payload: ChargeUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ChargeDetail:
    # 행을 잠근다. 금액을 낮추는 사이에 다른 요청이 배분을 추가하면 검사가 무의미해진다.
    charge = (
        await session.scalars(
            select(Charge)
            .where(Charge.id == charge_id, Charge.owner_id == owner_id)
            .with_for_update()
        )
    ).one_or_none()
    if charge is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)

    changes = payload.model_dump(exclude_unset=True)
    if "amount" in changes:
        if payload.amount is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail="금액을 비울 수 없습니다."
            )
        if charge.canceled_at is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, detail="취소된 청구의 금액은 바꿀 수 없습니다."
            )
        allocated = (await allocated_totals(session, owner_id, charge_ids=[charge.id]))[charge.id]
        if payload.amount < allocated:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=f"이미 {allocated:,}원이 배분되어 있어 그보다 낮출 수 없습니다.",
            )

    for field, value in changes.items():
        setattr(charge, field, value)
    if "amount" in changes:
        # 부가세는 이 청구를 만들 때의 방식으로 다시 나눈다(§3.1.5).
        charge.vat_amount = resplit_vat(charge.amount, charge.vat_mode).vat
    await session.flush()
    return await _detail(session, owner_id, charge_id)


@router.post("/{charge_id}/cancel", response_model=ChargeDetail)
async def cancel_charge(
    charge_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ChargeDetail:
    """청구 취소. 유효한 배분이 남아 있으면 거부한다. 배분을 먼저 취소해야 잔액이 정리된다."""
    charge = (
        await session.scalars(
            select(Charge)
            .where(Charge.id == charge_id, Charge.owner_id == owner_id)
            .with_for_update()
        )
    ).one_or_none()
    if charge is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    if charge.canceled_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="이미 취소된 청구입니다.")

    allocated = (await allocated_totals(session, owner_id, charge_ids=[charge.id]))[charge.id]
    if allocated > 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"배분된 수납 {allocated:,}원이 있습니다. 배분을 먼저 취소하세요.",
        )

    charge.canceled_at = datetime.now(UTC)
    charge.canceled_reason = payload.reason
    await session.flush()
    return await _detail(session, owner_id, charge_id)
