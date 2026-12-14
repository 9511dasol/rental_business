"""계약 CRUD. 기획서 §5.4.

unit_id·tenant_id·previous_lease_id는 클라이언트가 보낸 값이므로 전부 소유자
확인을 거친다. 복합 외래키가 DB에서도 막아주지만(§8.2), 거기까지 가면 500이
떨어진다. 404로 명확히 끊는다.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.core.db import SessionDep
from app.core.deps import ensure_exists, get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import Building, Lease, Tenant, Unit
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

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(lease, field, value)

    # 날짜는 둘 중 하나만 보내도 순서가 깨질 수 있다. 병합된 결과로 다시 본다.
    # (LeaseUpdate의 validator는 보내지 않은 쪽을 모르므로 여기서 봐야 한다)
    if lease.end_date < lease.start_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="종료일이 시작일보다 빠를 수 없습니다.",
        )

    async with integrity_guard(session, "계약을 수정할 수 없습니다."):
        await session.commit()
    await session.refresh(lease)
    return lease


@router.delete("/{lease_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lease(
    lease_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> None:
    """청구가 발행된 계약은 삭제되지 않는다(charges -> leases가 RESTRICT).

    중도 종료는 삭제가 아니라 status를 ENDED로 바꾸는 것이다(§5.4).
    """
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)
    await session.delete(lease)
    async with integrity_guard(
        session, "청구가 발행된 계약은 삭제할 수 없습니다. 상태를 ENDED로 바꾸세요."
    ):
        await session.commit()
