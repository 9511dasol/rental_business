"""호실 CRUD. 기획서 §5.3.

생성은 건물 하위 경로(/buildings/{id}/units), 단건 조회·수정·삭제는 /units/{id}로 받는다.
호실 ID만 알면 되는 화면에서 건물 ID까지 끌고 다니지 않게 하기 위함이다.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status
from sqlalchemy import select

from app.core.db import SessionDep
from app.core.deps import get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import Building, Unit
from app.schemas import UnitCreate, UnitRead, UnitUpdate

building_units = APIRouter(prefix="/buildings/{building_id}/units", tags=["units"])
units = APIRouter(prefix="/units", tags=["units"])

NOT_FOUND = "호실을 찾을 수 없습니다."
BUILDING_NOT_FOUND = "건물을 찾을 수 없습니다."
DUPLICATE_LABEL = "같은 건물에 이미 있는 호수입니다."


@building_units.get("", response_model=list[UnitRead])
async def list_units(
    building_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> list[Unit]:
    # 건물 소유자 확인을 먼저 한다. 건너뛰면 남의 건물에 대해 '빈 목록'을 돌려주게 되는데,
    # 그것만으로도 그 건물 ID의 존재 여부가 드러난다.
    await get_owned_or_404(session, Building, building_id, owner_id, detail=BUILDING_NOT_FOUND)

    result = await session.execute(
        select(Unit)
        .where(Unit.building_id == building_id, Unit.owner_id == owner_id)
        .order_by(Unit.label)
    )
    return list(result.scalars())


@building_units.post("", response_model=UnitRead, status_code=status.HTTP_201_CREATED)
async def create_unit(
    building_id: uuid.UUID,
    payload: UnitCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Unit:
    await get_owned_or_404(session, Building, building_id, owner_id, detail=BUILDING_NOT_FOUND)

    unit = Unit(**payload.model_dump(), building_id=building_id, owner_id=owner_id)
    session.add(unit)
    # (building_id, label) 유니크 제약 — §8.3
    async with integrity_guard(session, DUPLICATE_LABEL):
        await session.commit()
    await session.refresh(unit)
    return unit


@units.get("/{unit_id}", response_model=UnitRead)
async def get_unit(
    unit_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Unit:
    return await get_owned_or_404(session, Unit, unit_id, owner_id, detail=NOT_FOUND)


@units.patch("/{unit_id}", response_model=UnitRead)
async def update_unit(
    unit_id: uuid.UUID,
    payload: UnitUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Unit:
    unit = await get_owned_or_404(session, Unit, unit_id, owner_id, detail=NOT_FOUND)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(unit, field, value)
    async with integrity_guard(session, DUPLICATE_LABEL):
        await session.commit()
    await session.refresh(unit)
    return unit


@units.delete("/{unit_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_unit(
    unit_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> None:
    unit = await get_owned_or_404(session, Unit, unit_id, owner_id, detail=NOT_FOUND)
    await session.delete(unit)
    async with integrity_guard(
        session, "계약이 남아 있는 호실은 삭제할 수 없습니다. 계약을 먼저 정리하세요."
    ):
        await session.commit()
