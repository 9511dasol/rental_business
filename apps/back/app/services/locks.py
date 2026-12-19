"""행 잠금. 합계를 검사하는 쓰기들이 서로 줄을 서게 한다.

잠그는 순서는 언제나 같아야 한다. 어긋나면 두 요청이 서로를 기다려 교착이 생긴다.
  - 보증금: 계약 행들을 id 순서로 → 그 계약에 속한 기록 행들을 id 순서로
  - 배분: 수납 행 → 대상 청구 행들을 id 순서로
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Charge, Lease, Receipt
from app.services.errors import NotFoundError

LEASE_NOT_FOUND = "계약을 찾을 수 없습니다."
CHARGE_NOT_FOUND = "청구를 찾을 수 없습니다."
RECEIPT_NOT_FOUND = "수납 기록을 찾을 수 없습니다."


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


async def lock_receipt(
    session: AsyncSession, owner_id: uuid.UUID, receipt_id: uuid.UUID
) -> Receipt:
    """수납 한 건을 잠근다. 없거나 남의 것이면 NotFoundError."""
    receipt = (
        await session.scalars(
            select(Receipt)
            .where(Receipt.id == receipt_id, Receipt.owner_id == owner_id)
            .with_for_update()
        )
    ).one_or_none()
    if receipt is None:
        raise NotFoundError(RECEIPT_NOT_FOUND)
    return receipt


async def lock_charges(
    session: AsyncSession, owner_id: uuid.UUID, charge_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, Charge]:
    """청구 행들을 id 순서로 잠그고 {id: 청구}로 돌려준다. 남의 청구는 빠진다."""
    locked = await session.scalars(
        select(Charge)
        .where(Charge.id.in_(list(charge_ids)), Charge.owner_id == owner_id)
        .order_by(Charge.id)
        .with_for_update()
    )
    return {charge.id: charge for charge in locked.all()}


async def lock_charge(session: AsyncSession, owner_id: uuid.UUID, charge_id: uuid.UUID) -> Charge:
    """청구 한 건을 잠근다. 없거나 남의 것이면 NotFoundError."""
    locked = await lock_charges(session, owner_id, [charge_id])
    if charge_id not in locked:
        raise NotFoundError(CHARGE_NOT_FOUND)
    return locked[charge_id]
