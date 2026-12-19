"""행 잠금. 보증금처럼 계약 단위로 합계를 검사하는 쓰기가 서로 줄을 서게 한다.

잠그는 순서는 항상
  1. 계약 행들을 id 순서로 (이 모듈)
  2. 그 계약에 속한 기록 행들을 id 순서로 (각 서비스)
이다. 순서가 어긋나면 갱신 넘김 짝을 양쪽에서 동시에 다룰 때 교착이 생긴다.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Lease
from app.services.errors import NotFoundError

LEASE_NOT_FOUND = "계약을 찾을 수 없습니다."


async def lock_leases_where(
    session: AsyncSession, owner_id: uuid.UUID, condition: ColumnElement[bool]
) -> list[Lease]:
    """조건에 맞는 내 계약 행들을 id 순서로 잠그고 돌려준다. 한 번의 SELECT ... FOR UPDATE."""
    locked = await session.scalars(
        select(Lease)
        .where(Lease.owner_id == owner_id, condition)
        .order_by(Lease.id)
        .with_for_update()
    )
    return list(locked.all())


async def lock_leases(
    session: AsyncSession, owner_id: uuid.UUID, lease_ids: Iterable[uuid.UUID]
) -> list[Lease]:
    """계약 행들을 id 순서로 잠그고 돌려준다. 남의 계약은 조건에서 빠진다."""
    ids = set(lease_ids)
    if not ids:
        return []
    return await lock_leases_where(session, owner_id, Lease.id.in_(ids))


async def lock_lease(
    session: AsyncSession,
    owner_id: uuid.UUID,
    lease_id: uuid.UUID,
    *,
    not_found: str = LEASE_NOT_FOUND,
) -> Lease:
    """계약 한 건을 잠근다. 없거나 남의 것이면 NotFoundError(not_found)."""
    locked = await lock_leases(session, owner_id, [lease_id])
    if not locked:
        raise NotFoundError(not_found)
    return locked[0]
