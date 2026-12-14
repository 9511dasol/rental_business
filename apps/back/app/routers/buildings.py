"""건물 CRUD. 기획서 §5.2, §7.1."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select

from app.core.db import SessionDep
from app.core.deps import get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import Building, Lease, Unit
from app.models.enums import BuildingType, LeaseStatus
from app.schemas import BuildingCreate, BuildingRead, BuildingUpdate, BuildingWithCounts

router = APIRouter(prefix="/buildings", tags=["buildings"])

NOT_FOUND = "건물을 찾을 수 없습니다."


@router.get("", response_model=list[BuildingWithCounts])
async def list_buildings(
    session: SessionDep,
    owner_id: CurrentUserId,
    type: Annotated[BuildingType | None, Query(description="부동산 유형 필터")] = None,
) -> list[BuildingWithCounts]:
    """건물 목록과 호실 현황.

    입주 수는 ACTIVE 계약이 걸린 호실 수다. 한 호실에 ACTIVE 계약이 둘 이상
    생기는 경우(기간 겹침 허용 여부는 §10 미결)에도 호실이 중복 집계되지 않도록
    distinct로 센다.
    """
    stmt = (
        select(
            Building,
            func.count(func.distinct(Unit.id)).label("unit_count"),
            func.count(func.distinct(Lease.unit_id)).label("occupied_count"),
        )
        .outerjoin(Unit, Unit.building_id == Building.id)
        .outerjoin(
            Lease,
            (Lease.unit_id == Unit.id) & (Lease.status == LeaseStatus.ACTIVE),
        )
        .where(Building.owner_id == owner_id)
        .group_by(Building.id)
        .order_by(Building.name)
    )
    if type is not None:
        stmt = stmt.where(Building.type == type)

    rows = (await session.execute(stmt)).all()
    return [
        BuildingWithCounts(
            **BuildingRead.model_validate(building).model_dump(),
            unit_count=unit_count,
            occupied_count=occupied_count,
            vacant_count=unit_count - occupied_count,
        )
        for building, unit_count, occupied_count in rows
    ]


@router.post("", response_model=BuildingRead, status_code=status.HTTP_201_CREATED)
async def create_building(
    payload: BuildingCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Building:
    # owner_id는 요청 본문이 아니라 검증된 토큰에서만 온다.
    building = Building(**payload.model_dump(), owner_id=owner_id)
    session.add(building)
    async with integrity_guard(session, "건물을 저장할 수 없습니다."):
        await session.commit()
    await session.refresh(building)
    return building


@router.get("/{building_id}", response_model=BuildingRead)
async def get_building(
    building_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Building:
    return await get_owned_or_404(session, Building, building_id, owner_id, detail=NOT_FOUND)


@router.patch("/{building_id}", response_model=BuildingRead)
async def update_building(
    building_id: uuid.UUID,
    payload: BuildingUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Building:
    building = await get_owned_or_404(session, Building, building_id, owner_id, detail=NOT_FOUND)
    # exclude_unset: 보내지 않은 필드는 건드리지 않는다. null을 명시적으로 보내면 지워진다.
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(building, field, value)
    async with integrity_guard(session, "건물을 수정할 수 없습니다."):
        await session.commit()
    await session.refresh(building)
    return building


@router.delete("/{building_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_building(
    building_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> None:
    """건물 삭제. 호실은 함께 지워지지만 계약이 남아 있으면 거부된다.

    leases -> units 외래키가 RESTRICT이기 때문이다. 계약·수납 이력은 보존
    대상이므로(§8.3) 건물을 지운다고 조용히 사라지면 안 된다.
    """
    building = await get_owned_or_404(session, Building, building_id, owner_id, detail=NOT_FOUND)
    await session.delete(building)
    async with integrity_guard(
        session, "계약이 남아 있는 건물은 삭제할 수 없습니다. 계약을 먼저 정리하세요."
    ):
        await session.commit()
