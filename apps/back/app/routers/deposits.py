"""보증금 기록. 기획서 §3.1.6 (결정 D-045).

앱은 보증금을 받거나 돌려주지 않는다. 임대인 계좌에서 일어난 일을 기록만 한다.
기록은 지우지 않는다. 잘못 넣었으면 사유를 남기고 취소한다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.core.db import SessionDep
from app.core.deps import get_owned_or_404
from app.core.security import CurrentUserId
from app.models import DepositEntry, Lease
from app.models.enums import DepositDirection
from app.schemas import DepositEntryCreate, DepositEntryRead, DepositEntryUpdate, DepositSummary
from app.schemas.billing import ReasonIn
from app.services.deposits import deposit_totals

lease_deposits = APIRouter(prefix="/leases/{lease_id}", tags=["deposits"])
deposit_entries = APIRouter(prefix="/deposit-entries", tags=["deposits"])

LEASE_NOT_FOUND = "계약을 찾을 수 없습니다."
NOT_FOUND = "보증금 기록을 찾을 수 없습니다."


async def _summary(session, owner_id: uuid.UUID, lease: Lease) -> DepositSummary:
    totals = (await deposit_totals(session, owner_id, [lease.id]))[lease.id]
    entries = (
        await session.scalars(
            select(DepositEntry)
            .where(DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease.id)
            .order_by(
                DepositEntry.occurred_on.asc().nulls_last(),
                DepositEntry.due_date.asc().nulls_last(),
                DepositEntry.created_at,
            )
        )
    ).all()
    return DepositSummary(
        lease_id=lease.id,
        deposit=lease.deposit,
        held=totals.held,
        received=totals.received,
        returned=totals.returned,
        planned_in=totals.planned_in,
        planned_out=totals.planned_out,
        mismatch=totals.held != lease.deposit,
        entries=[DepositEntryRead.model_validate(e) for e in entries],
    )


@lease_deposits.get("/deposit", response_model=DepositSummary)
async def get_deposit(
    lease_id: uuid.UUID, session: SessionDep, owner_id: CurrentUserId
) -> DepositSummary:
    """계약의 보증금 현황과 기록 전체(취소한 것 포함)."""
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=LEASE_NOT_FOUND)
    return await _summary(session, owner_id, lease)


@lease_deposits.post(
    "/deposit-entries", response_model=DepositSummary, status_code=status.HTTP_201_CREATED
)
async def create_deposit_entry(
    lease_id: uuid.UUID,
    payload: DepositEntryCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> DepositSummary:
    """보증금을 받거나 돌려준 기록, 또는 예정을 넣는다.

    돌려준 금액이 보유 보증금보다 크면 거부한다. 다만 예정 기록(실제 날짜 없음)은 막지 않는다.
    """
    # 계약 행을 잠근다. 동시에 두 '반환'을 넣어 보유 보증금이 음수가 되는 것을 막는다.
    lease = (
        await session.scalars(
            select(Lease).where(Lease.id == lease_id, Lease.owner_id == owner_id).with_for_update()
        )
    ).one_or_none()
    if lease is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=LEASE_NOT_FOUND)

    if payload.direction is DepositDirection.OUT and payload.occurred_on is not None:
        held = (await deposit_totals(session, owner_id, [lease.id]))[lease.id].held
        if payload.amount > held:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=(
                    f"보유 보증금 {held:,}원보다 많이 돌려줄 수 없습니다. "
                    "받은 기록을 먼저 넣으세요."
                ),
            )

    session.add(DepositEntry(**payload.model_dump(), owner_id=owner_id, lease_id=lease.id))
    await session.flush()
    return await _summary(session, owner_id, lease)


async def _lock_entries(
    session, owner_id: uuid.UUID, entry_id: uuid.UUID
) -> tuple[DepositEntry, DepositEntry | None]:
    """기록(과 갱신 넘김의 짝)을 고치기 전에 잠근다. (기록, 짝)을 돌려준다.

    보유 보증금 검사는 계약 단위라서, 기록 행이 아니라 계약 행을 잠가야 같은 계약에 대한
    다른 쓰기(새 기록, 갱신 넘김, 다른 기록의 수정·취소)와 줄을 선다. 잠그는 순서:
      1. 기록이 속한 계약들을 id 순서로 (create_deposit_entry·갱신도 계약 행을 잠근다)
      2. 기록들을 id 순서로
    짝의 양쪽에서 동시에 취소해도 같은 순서로 잠그므로 교착이 생기지 않는다.
    """
    peek = (
        await session.execute(
            select(DepositEntry.lease_id, DepositEntry.counterpart_id).where(
                DepositEntry.id == entry_id, DepositEntry.owner_id == owner_id
            )
        )
    ).one_or_none()
    if peek is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    entry_ids = sorted({entry_id, *([peek.counterpart_id] if peek.counterpart_id else [])})
    lease_ids = (
        await session.scalars(
            select(DepositEntry.lease_id).where(
                DepositEntry.owner_id == owner_id, DepositEntry.id.in_(entry_ids)
            )
        )
    ).all()
    await session.execute(
        select(Lease.id)
        .where(Lease.owner_id == owner_id, Lease.id.in_(sorted(set(lease_ids))))
        .order_by(Lease.id)
        .with_for_update()
    )
    rows = (
        await session.scalars(
            select(DepositEntry)
            .where(DepositEntry.owner_id == owner_id, DepositEntry.id.in_(entry_ids))
            .order_by(DepositEntry.id)
            .with_for_update()
        )
    ).all()
    by_id = {row.id: row for row in rows}
    if entry_id not in by_id:
        # 잠그기 전에 계약 삭제와 함께 지워졌다.
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    entry = by_id[entry_id]
    counterpart = by_id.get(entry.counterpart_id) if entry.counterpart_id else None
    return entry, counterpart


@deposit_entries.patch("/{entry_id}", response_model=DepositSummary)
async def update_deposit_entry(
    entry_id: uuid.UUID,
    payload: DepositEntryUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> DepositSummary:
    """예정 기록에 실제 날짜를 채우거나 날짜·메모를 고친다."""
    entry, _ = await _lock_entries(session, owner_id, entry_id)
    if entry.canceled_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="취소된 기록은 고칠 수 없습니다.")
    if entry.counterpart_id is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="갱신 때 자동으로 만든 넘김 기록은 고칠 수 없습니다. 취소하고 다시 넣으세요.",
        )

    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(entry, field, value)
    if entry.occurred_on is None and entry.due_date is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="실제 날짜나 예정일 중 하나는 있어야 합니다.",
        )

    lease = await get_owned_or_404(session, Lease, entry.lease_id, owner_id, detail=NOT_FOUND)
    # 예정이던 반환에 실제 날짜를 채우는 순간 보유 보증금이 음수가 될 수 있다.
    # 거부하면 예외로 요청 트랜잭션 전체가 롤백된다(core/db.py).
    await session.flush()
    held = (await deposit_totals(session, owner_id, [lease.id]))[lease.id].held
    if held < 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="돌려준 금액이 받은 금액보다 많아집니다. 받은 기록을 먼저 넣으세요.",
        )
    return await _summary(session, owner_id, lease)


@deposit_entries.post("/{entry_id}/cancel", response_model=DepositSummary)
async def cancel_deposit_entry(
    entry_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> DepositSummary:
    """기록 취소. 행은 지우지 않는다. 갱신 넘김 기록이면 짝도 함께 취소한다.

    받은 기록을 취소해 보유 보증금이 음수가 되면 거부한다. 돌려준 기록을 먼저 취소해야 한다.
    """
    entry, counterpart = await _lock_entries(session, owner_id, entry_id)
    if entry.canceled_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="이미 취소된 기록입니다.")

    now = datetime.now(UTC)
    targets = [entry] if counterpart is None else [entry, counterpart]
    for target in targets:
        if target.canceled_at is None:
            target.canceled_at = now
            target.canceled_reason = payload.reason
    await session.flush()

    lease_ids = {target.lease_id for target in targets}
    totals = await deposit_totals(session, owner_id, lease_ids)
    if any(t.held < 0 for t in totals.values()):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=(
                "이 기록을 취소하면 보유 보증금이 0원보다 적어집니다. "
                "돌려준 기록을 먼저 취소하세요."
            ),
        )

    lease = await get_owned_or_404(session, Lease, entry.lease_id, owner_id, detail=NOT_FOUND)
    return await _summary(session, owner_id, lease)
