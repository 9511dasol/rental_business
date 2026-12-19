"""계약 API. 기획서 §5.4.

unit_id·tenant_id·previous_lease_id는 클라이언트가 보낸 값이므로 전부 소유자
확인을 거친다. 복합 외래키가 DB에서도 막아주지만(§8.2), 거기까지 가면 500이
떨어진다. 404로 명확히 끊는다.

규칙(부가세 설정, 전세 조건, 만기 판단)은 services/leases.py, 보증금은
services/deposits.py 에 있다. 여기서는 요청을 받아 순서대로 부른다.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.deps import ensure_exists, get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import Building, Lease, Unit
from app.models.enums import LeaseStatus, LeaseType
from app.schemas import ExpiringLease, LeaseCreate, LeaseRead, LeaseUpdate
from app.services import leases as lease_service
from app.services.billing_rules import today_in
from app.services.locks import LEASE_NOT_FOUND

router = APIRouter(prefix="/leases", tags=["leases"])


@router.get("", response_model=list[LeaseRead])
async def list_leases(
    session: SessionDep,
    owner_id: CurrentUserId,
    building_id: Annotated[uuid.UUID | None, Query()] = None,
    unit_id: Annotated[uuid.UUID | None, Query()] = None,
    status_filter: Annotated[LeaseStatus | None, Query(alias="status")] = None,
    lease_type: Annotated[LeaseType | None, Query()] = None,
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
    if lease_type is not None:
        stmt = stmt.where(Lease.lease_type == lease_type)

    result = await session.execute(stmt)
    return list(result.scalars())


@router.get("/expiring", response_model=list[ExpiringLease])
async def list_expiring(
    session: SessionDep,
    owner_id: CurrentUserId,
    within_days: Annotated[int, Query(ge=0, le=730, description="만기까지 남은 날")] = 90,
) -> list[ExpiringLease]:
    """계약 만기 목록(§3.1.6). 돌려줄 보증금을 미리 준비하게 하려는 목록이다.

    만기가 within_days 안에 있는 진행 중 계약과, 끝났는데 보증금이 남은 계약.
    """
    today = today_in(get_settings().app_timezone)
    return await lease_service.expiring_leases(
        session, owner_id, today=today, within_days=within_days
    )


@router.post("", response_model=LeaseRead, status_code=status.HTTP_201_CREATED)
async def create_lease(
    payload: LeaseCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    """계약 등록. previous_lease_id 가 있으면 갱신이고, 보유 보증금이 새 계약으로 넘어간다."""
    async with integrity_guard(session, "계약을 저장할 수 없습니다."):
        lease = await lease_service.create_lease(session, owner_id, payload)
        await session.commit()
    await session.refresh(lease)
    return lease


@router.get("/{lease_id}", response_model=LeaseRead)
async def get_lease(
    lease_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    return await get_owned_or_404(session, Lease, lease_id, owner_id, detail=LEASE_NOT_FOUND)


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
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=LEASE_NOT_FOUND)
    await lease_service.update_lease(
        session, owner_id, lease, payload.model_dump(exclude_unset=True)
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
    """계약 삭제. 수납이 한 번이라도 배분된 청구가 있거나, 취소하지 않은 보증금 기록이
    있으면 거부된다. 보증금 기록을 모두 취소하면 지울 수 있다(§3.1.6).

    중도 종료는 삭제가 아니라 status를 ENDED로 바꾸는 것이다(§5.4).
    """
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=LEASE_NOT_FOUND)
    await lease_service.prepare_lease_delete(session, owner_id, lease)
    await session.delete(lease)
    async with integrity_guard(
        session,
        "수납 이력이 있는 계약은 삭제할 수 없습니다. 상태를 ENDED 또는 CANCELLED로 바꾸세요.",
    ):
        await session.commit()
