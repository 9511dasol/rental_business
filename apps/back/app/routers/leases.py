"""계약 CRUD. 기획서 §5.4.

unit_id·tenant_id·previous_lease_id는 클라이언트가 보낸 값이므로 전부 소유자
확인을 거친다. 복합 외래키가 DB에서도 막아주지만(§8.2), 거기까지 가면 500이
떨어진다. 404로 명확히 끊는다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, exists, select, update

from app.core.db import SessionDep
from app.core.deps import ensure_exists, get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import Building, Charge, Lease, PaymentAllocation, Tenant, Unit
from app.models.enums import LeaseStatus
from app.schemas import LeaseCreate, LeaseRead, LeaseUpdate

router = APIRouter(prefix="/leases", tags=["leases"])

NOT_FOUND = "계약을 찾을 수 없습니다."


@router.get("", response_model=list[LeaseRead])
async def list_leases(
    session: SessionDep,
    owner_id: CurrentUserId,
    building_id: Annotated[uuid.UUID | None, Query()] = None,
    unit_id: Annotated[uuid.UUID | None, Query()] = None,
    status_filter: Annotated[LeaseStatus | None, Query(alias="status")] = None,
) -> list[Lease]:
    """계약 목록. 만료가 가까운 순으로 돌려준다(§5.4의 만료 예정 화면)."""
    stmt = select(Lease).where(Lease.owner_id == owner_id).order_by(Lease.end_date)

    if building_id is not None:
        await ensure_exists(
            session, Building, building_id, owner_id, detail="건물을 찾을 수 없습니다."
        )
        stmt = stmt.join(Unit, Unit.id == Lease.unit_id).where(Unit.building_id == building_id)
    if unit_id is not None:
        stmt = stmt.where(Lease.unit_id == unit_id)
    if status_filter is not None:
        stmt = stmt.where(Lease.status == status_filter)

    result = await session.execute(stmt)
    return list(result.scalars())


@router.post("", response_model=LeaseRead, status_code=status.HTTP_201_CREATED)
async def create_lease(
    payload: LeaseCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    await ensure_exists(session, Unit, payload.unit_id, owner_id, detail="호실을 찾을 수 없습니다.")
    await ensure_exists(
        session, Tenant, payload.tenant_id, owner_id, detail="임차인을 찾을 수 없습니다."
    )
    if payload.previous_lease_id is not None:
        await ensure_exists(
            session,
            Lease,
            payload.previous_lease_id,
            owner_id,
            detail="이전 계약을 찾을 수 없습니다.",
        )

    lease = Lease(**payload.model_dump(), owner_id=owner_id)
    session.add(lease)
    async with integrity_guard(session, "계약을 저장할 수 없습니다."):
        await session.commit()
    await session.refresh(lease)
    return lease


@router.get("/{lease_id}", response_model=LeaseRead)
async def get_lease(
    lease_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    return await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)


@router.patch("/{lease_id}", response_model=LeaseRead)
async def update_lease(
    lease_id: uuid.UUID,
    payload: LeaseUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    """계약 수정.

    호실·임차인은 바꿀 수 없다. 다른 호실의 계약이 되는 것은 수정이 아니라
    새 계약이고, 이미 발행된 청구가 엉뚱한 호실에 붙게 된다.
    """
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)
    was_cancelled = lease.status == LeaseStatus.CANCELLED

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(lease, field, value)

    # 날짜는 둘 중 하나만 보내도 순서가 깨질 수 있다. 병합된 결과로 다시 본다.
    # (LeaseUpdate의 validator는 보내지 않은 쪽을 모르므로 여기서 봐야 한다)
    if lease.end_date < lease.start_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="종료일이 시작일보다 빠를 수 없습니다.",
        )

    if lease.status == LeaseStatus.CANCELLED and not was_cancelled:
        await _cancel_unpaid_charges(session, owner_id, lease.id)

    async with integrity_guard(session, "계약을 수정할 수 없습니다."):
        await session.commit()
    await session.refresh(lease)
    return lease


def _untouched(owner_id: uuid.UUID):
    """배분 이력(취소된 것 포함)이 한 번도 없는 청구."""
    return ~exists().where(
        PaymentAllocation.owner_id == owner_id,
        PaymentAllocation.charge_id == Charge.id,
    )


async def _cancel_unpaid_charges(session, owner_id: uuid.UUID, lease_id: uuid.UUID) -> None:
    """계약이 취소되면 자동 생성된 청구가 미수로 남지 않게 함께 취소한다.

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


@router.delete("/{lease_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lease(
    lease_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> None:
    """계약 삭제. 수납이 한 번이라도 배분된 청구가 있으면 거부된다.

    청구는 조회할 때 자동으로 생기므로(§3.1.1), 잘못 등록한 계약도 이미 청구를 갖고
    있을 수 있다. 배분 이력이 전혀 없는 청구는 계약에서 파생된 값일 뿐이라 함께 지운다.
    배분 이력이 있는 청구는 charges -> leases RESTRICT 가 삭제를 막는다.

    중도 종료는 삭제가 아니라 status를 ENDED로 바꾸는 것이다(§5.4).
    """
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)
    await session.execute(
        delete(Charge).where(
            Charge.owner_id == owner_id,
            Charge.lease_id == lease.id,
            _untouched(owner_id),
        )
    )
    await session.delete(lease)
    async with integrity_guard(
        session,
        "수납 이력이 있는 계약은 삭제할 수 없습니다. 상태를 ENDED 또는 CANCELLED로 바꾸세요.",
    ):
        await session.commit()
