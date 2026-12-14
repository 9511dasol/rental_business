"""임차인 CRUD. 기획서 §5.4."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select

from app.core.db import SessionDep
from app.core.deps import get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import Tenant
from app.schemas import TenantCreate, TenantRead, TenantUpdate

router = APIRouter(prefix="/tenants", tags=["tenants"])

NOT_FOUND = "임차인을 찾을 수 없습니다."


@router.get("", response_model=list[TenantRead])
async def list_tenants(
    session: SessionDep,
    owner_id: CurrentUserId,
    q: Annotated[str | None, Query(description="이름·연락처 검색")] = None,
) -> list[Tenant]:
    stmt = select(Tenant).where(Tenant.owner_id == owner_id).order_by(Tenant.name)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(Tenant.name.ilike(pattern) | Tenant.phone.ilike(pattern))
    result = await session.execute(stmt)
    return list(result.scalars())


@router.post("", response_model=TenantRead, status_code=status.HTTP_201_CREATED)
async def create_tenant(
    payload: TenantCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Tenant:
    # 동명이인을 막지 않는다. 실제로 있을 수 있고, 매칭 단계에서 구분하는 문제다(§6.3).
    tenant = Tenant(**payload.model_dump(), owner_id=owner_id)
    session.add(tenant)
    async with integrity_guard(session, "임차인을 저장할 수 없습니다."):
        await session.commit()
    await session.refresh(tenant)
    return tenant


@router.get("/{tenant_id}", response_model=TenantRead)
async def get_tenant(
    tenant_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Tenant:
    return await get_owned_or_404(session, Tenant, tenant_id, owner_id, detail=NOT_FOUND)


@router.patch("/{tenant_id}", response_model=TenantRead)
async def update_tenant(
    tenant_id: uuid.UUID,
    payload: TenantUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Tenant:
    tenant = await get_owned_or_404(session, Tenant, tenant_id, owner_id, detail=NOT_FOUND)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(tenant, field, value)
    async with integrity_guard(session, "임차인을 수정할 수 없습니다."):
        await session.commit()
    await session.refresh(tenant)
    return tenant


@router.delete("/{tenant_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tenant(
    tenant_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> None:
    """계약 이력이 있으면 거부된다. 종료된 계약도 보존 대상이다(§8.3)."""
    tenant = await get_owned_or_404(session, Tenant, tenant_id, owner_id, detail=NOT_FOUND)
    await session.delete(tenant)
    async with integrity_guard(session, "계약 이력이 있는 임차인은 삭제할 수 없습니다."):
        await session.commit()
