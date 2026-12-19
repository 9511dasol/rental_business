"""보증금 기록의 업무 규칙. 기획서 §3.1.6 (결정 D-045).

보증금은 청구·수납과 섞지 않는다. 여기서 만드는 숫자는 수납 합계나 임대수입 합산에
들어가지 않는다. 앱은 보증금을 받거나 돌려주지 않고, 임대인 계좌에서 일어난 일을 기록만
한다. 기록은 지우지 않는다. 잘못 넣었으면 사유를 남기고 취소한다.

동시성: 보유 보증금(받은 합계 - 돌려준 합계)은 계약 단위로 검사하므로, 보증금을 바꾸는
모든 쓰기는 먼저 계약 행을 잠근다. 잠그는 순서는 services/locks.py 에 적었다.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import case, delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import DepositEntry, Lease
from app.models.enums import DepositDirection, DepositEntryKind
from app.schemas.deposit import DepositEntryCreate, DepositEntryRead, DepositSummary
from app.services.errors import ConflictError, InvalidError, NotFoundError
from app.services.locks import lock_lease, lock_leases, lock_leases_where

ENTRY_NOT_FOUND = "보증금 기록을 찾을 수 없습니다."


# ---------------------------------------------------------------------------
# 합계
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DepositTotals:
    received: int = 0
    returned: int = 0
    planned_in: int = 0
    planned_out: int = 0

    @property
    def held(self) -> int:
        """보유 보증금 = 실제로 받은 합계 - 실제로 돌려준 합계."""
        return self.received - self.returned


def _sum_where(direction: DepositDirection, *, occurred: bool):
    """방향과 '실제로 일어났는지'가 맞는 기록 금액의 합(SQL 식)."""
    happened = (
        DepositEntry.occurred_on.is_not(None) if occurred else DepositEntry.occurred_on.is_(None)
    )
    matches = happened & (DepositEntry.direction == direction)
    return func.coalesce(func.sum(case((matches, DepositEntry.amount), else_=0)), 0)


async def deposit_totals(
    session: AsyncSession, owner_id: uuid.UUID, lease_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, DepositTotals]:
    """계약별 보증금 합계. 취소한 기록은 뺀다. 기록이 없는 계약은 0으로 채운다."""
    ids = list(lease_ids)
    if not ids:
        return {}

    rows = await session.execute(
        select(
            DepositEntry.lease_id,
            _sum_where(DepositDirection.IN, occurred=True),
            _sum_where(DepositDirection.OUT, occurred=True),
            _sum_where(DepositDirection.IN, occurred=False),
            _sum_where(DepositDirection.OUT, occurred=False),
        )
        .where(
            DepositEntry.owner_id == owner_id,
            DepositEntry.lease_id.in_(ids),
            DepositEntry.canceled_at.is_(None),
        )
        .group_by(DepositEntry.lease_id)
    )
    result = {lease_id: DepositTotals() for lease_id in ids}
    for lease_id, received, returned, planned_in, planned_out in rows.all():
        result[lease_id] = DepositTotals(
            int(received), int(returned), int(planned_in), int(planned_out)
        )
    return result


async def held_of(session: AsyncSession, owner_id: uuid.UUID, lease_id: uuid.UUID) -> int:
    """계약 한 건의 보유 보증금."""
    return (await deposit_totals(session, owner_id, [lease_id]))[lease_id].held


async def _ensure_not_negative(
    session: AsyncSession, owner_id: uuid.UUID, lease_ids: Iterable[uuid.UUID], message: str
) -> None:
    """바꾼 내용을 반영한 뒤 보유 보증금이 음수인 계약이 있으면 거부한다.

    거부하면 예외로 요청 트랜잭션 전체가 롤백된다(core/db.py).
    """
    await session.flush()
    totals = await deposit_totals(session, owner_id, lease_ids)
    if any(t.held < 0 for t in totals.values()):
        raise ConflictError(message)


async def deposit_summary(
    session: AsyncSession, owner_id: uuid.UUID, lease: Lease
) -> DepositSummary:
    """계약의 보증금 현황과 기록 전체(취소한 것 포함)."""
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


# ---------------------------------------------------------------------------
# 잠금
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LockedEntry:
    entry: DepositEntry
    counterpart: DepositEntry | None  # 갱신 넘김의 짝
    lease: Lease  # entry 가 속한 계약(잠김)


async def _lock_entry_pair(
    session: AsyncSession, owner_id: uuid.UUID, entry_id: uuid.UUID
) -> LockedEntry:
    """기록과 (갱신 넘김이면) 그 짝을, 속한 계약들부터 잠근다.

    어느 계약을 잠글지 알아야 하므로 먼저 잠금 없이 훑어본다. 짝은 만들 때 정해지고
    바뀌지 않으므로 훑어본 값을 써도 된다.
    """
    peek = (
        await session.execute(
            select(DepositEntry.counterpart_id).where(
                DepositEntry.id == entry_id, DepositEntry.owner_id == owner_id
            )
        )
    ).one_or_none()
    if peek is None:
        raise NotFoundError(ENTRY_NOT_FOUND)

    entry_ids = sorted({entry_id, *([peek.counterpart_id] if peek.counterpart_id else [])})
    lease_ids = await session.scalars(
        select(DepositEntry.lease_id).where(
            DepositEntry.owner_id == owner_id, DepositEntry.id.in_(entry_ids)
        )
    )
    leases = {lease.id: lease for lease in await lock_leases(session, owner_id, lease_ids.all())}

    rows = await session.scalars(
        select(DepositEntry)
        .where(DepositEntry.owner_id == owner_id, DepositEntry.id.in_(entry_ids))
        .order_by(DepositEntry.id)
        .with_for_update()
    )
    by_id = {row.id: row for row in rows.all()}
    if entry_id not in by_id:
        # 잠그기 전에 계약 삭제와 함께 지워졌다.
        raise NotFoundError(ENTRY_NOT_FOUND)
    entry = by_id[entry_id]
    counterpart = by_id.get(entry.counterpart_id) if entry.counterpart_id else None
    return LockedEntry(entry, counterpart, leases[entry.lease_id])


# ---------------------------------------------------------------------------
# 기록 추가·수정·취소
# ---------------------------------------------------------------------------


async def add_entry(
    session: AsyncSession, owner_id: uuid.UUID, lease_id: uuid.UUID, payload: DepositEntryCreate
) -> Lease:
    """보증금을 받거나 돌려준 기록, 또는 예정을 넣는다. 기록이 붙은 계약을 돌려준다.

    돌려준 금액이 보유 보증금보다 크면 거부한다. 예정 기록(실제 날짜 없음)은 막지 않는다.
    """
    lease = await lock_lease(session, owner_id, lease_id)

    if payload.direction is DepositDirection.OUT and payload.occurred_on is not None:
        held = await held_of(session, owner_id, lease.id)
        if payload.amount > held:
            raise ConflictError(
                f"보유 보증금 {held:,}원보다 많이 돌려줄 수 없습니다. 받은 기록을 먼저 넣으세요."
            )

    session.add(DepositEntry(**payload.model_dump(), owner_id=owner_id, lease_id=lease.id))
    await session.flush()
    return lease


async def update_entry(
    session: AsyncSession, owner_id: uuid.UUID, entry_id: uuid.UUID, changes: dict[str, Any]
) -> Lease:
    """예정 기록에 실제 날짜를 채우거나 날짜·메모를 고친다. 기록이 붙은 계약을 돌려준다.

    금액·종류가 틀렸으면 고치지 않고 취소한 뒤 다시 넣는다(수납과 같은 방식).
    """
    locked = await _lock_entry_pair(session, owner_id, entry_id)
    entry = locked.entry
    if entry.canceled_at is not None:
        raise ConflictError("취소된 기록은 고칠 수 없습니다.")
    if entry.counterpart_id is not None:
        raise ConflictError(
            "갱신 때 자동으로 만든 넘김 기록은 고칠 수 없습니다. 취소하고 다시 넣으세요."
        )

    for field, value in changes.items():
        setattr(entry, field, value)
    if entry.occurred_on is None and entry.due_date is None:
        raise InvalidError("실제 날짜나 예정일 중 하나는 있어야 합니다.")

    # 예정이던 반환에 실제 날짜를 채우는 순간 보유 보증금이 음수가 될 수 있다.
    await _ensure_not_negative(
        session,
        owner_id,
        [entry.lease_id],
        "돌려준 금액이 받은 금액보다 많아집니다. 받은 기록을 먼저 넣으세요.",
    )
    return locked.lease


async def cancel_entry(
    session: AsyncSession, owner_id: uuid.UUID, entry_id: uuid.UUID, reason: str
) -> Lease:
    """기록 취소. 행은 지우지 않는다. 갱신 넘김 기록이면 짝도 함께 취소한다.

    받은 기록을 취소해 보유 보증금이 음수가 되면 거부한다. 돌려준 기록을 먼저 취소해야
    한다. 기록이 붙은 계약을 돌려준다.
    """
    locked = await _lock_entry_pair(session, owner_id, entry_id)
    entry, counterpart = locked.entry, locked.counterpart
    if entry.canceled_at is not None:
        raise ConflictError("이미 취소된 기록입니다.")

    now = datetime.now(UTC)
    targets = [entry] if counterpart is None else [entry, counterpart]
    for target in targets:
        if target.canceled_at is None:
            target.canceled_at = now
            target.canceled_reason = reason

    await _ensure_not_negative(
        session,
        owner_id,
        {target.lease_id for target in targets},
        "이 기록을 취소하면 보유 보증금이 0원보다 적어집니다. 돌려준 기록을 먼저 취소하세요.",
    )
    return locked.lease


# ---------------------------------------------------------------------------
# 계약 갱신·삭제에서 쓰는 것
# ---------------------------------------------------------------------------


async def transfer_on_renewal(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    previous: Lease,
    new: Lease,
    on: date,
) -> int:
    """갱신 계약을 만들 때 이전 계약의 보유 보증금을 새 계약으로 넘긴다.

    호출 전에 previous 를 잠가 둬야 한다(services/locks.lock_lease). 같은 계약을 두 번
    동시에 갱신하면 보증금이 두 번 넘어가기 때문이다.

    이전 계약에 '새 계약으로 넘김'(OUT), 새 계약에 '이전 계약에서 넘겨받음'(IN)을 같은
    금액으로 만들고 서로를 counterpart_id 로 잇는다. 그러면 이전 계약의 보유 보증금이 0이
    되고, 새 계약은 넘겨받은 금액에서 시작한다. 실제로 오간 차액(증액분, 감액 반환)은
    사용자가 따로 적는다. 넘긴 금액을 돌려준다(보유 보증금이 0이면 아무것도 만들지 않는다).

    두 행이 서로를 참조하므로 하나를 먼저 넣고, 다른 하나를 넣은 뒤 첫 행을 갱신한다.
    (FK 는 문장마다 바로 검사된다)
    """
    held = await held_of(session, owner_id, previous.id)
    if held <= 0:
        return 0

    out_entry = DepositEntry(
        owner_id=owner_id,
        lease_id=previous.id,
        kind=DepositEntryKind.TRANSFER_OUT,
        direction=DepositDirection.OUT,
        amount=held,
        occurred_on=on,
        memo="갱신 계약으로 넘김(자동)",
    )
    session.add(out_entry)
    await session.flush()

    in_entry = DepositEntry(
        owner_id=owner_id,
        lease_id=new.id,
        kind=DepositEntryKind.TRANSFER_IN,
        direction=DepositDirection.IN,
        amount=held,
        occurred_on=on,
        counterpart_id=out_entry.id,
        memo="이전 계약에서 넘겨받음(자동)",
    )
    session.add(in_entry)
    await session.flush()

    out_entry.counterpart_id = in_entry.id
    await session.flush()
    return held


def _partner_lease_ids(owner_id: uuid.UUID, lease_id: uuid.UUID):
    """이 계약의 기록과 갱신 넘김 짝으로 이어진 다른 계약들(서브쿼리)."""
    partner = aliased(DepositEntry)
    return select(partner.lease_id).where(
        partner.owner_id == owner_id,
        partner.id.in_(
            select(DepositEntry.counterpart_id).where(
                DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease_id
            )
        ),
    )


async def clear_for_lease_delete(
    session: AsyncSession, owner_id: uuid.UUID, lease_id: uuid.UUID
) -> None:
    """계약을 지우기 전에 보증금 기록을 정리한다.

    취소하지 않은 기록이 하나라도 있으면 거부한다. 취소한 기록만 남았으면 지운다. 다른
    계약의 짝(갱신 넘김)이 이 계약의 기록을 가리키면 그 연결을 먼저 끊는다
    (counterpart FK 는 ON DELETE 동작이 없다. SET NULL 은 owner_id 까지 비운다).

    잠금: 이 계약과 짝이 걸린 상대 계약을 id 순서로 한 번에 잠근다(services/locks.py).
    잠근 뒤에 보는 '취소 안 된 기록' 검사는 동시에 들어오는 새 기록과도 줄을 선다.
    """
    await lock_leases_where(
        session,
        owner_id,
        (Lease.id == lease_id) | Lease.id.in_(_partner_lease_ids(owner_id, lease_id)),
    )

    live = await session.scalar(
        select(
            exists().where(
                DepositEntry.owner_id == owner_id,
                DepositEntry.lease_id == lease_id,
                DepositEntry.canceled_at.is_(None),
            )
        )
    )
    if live:
        raise ConflictError("보증금 기록이 있는 계약은 삭제할 수 없습니다. 기록을 먼저 취소하세요.")

    mine = select(DepositEntry.id).where(
        DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease_id
    )
    await session.execute(
        update(DepositEntry)
        .where(DepositEntry.owner_id == owner_id, DepositEntry.counterpart_id.in_(mine))
        .values(counterpart_id=None)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(DepositEntry).where(
            DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease_id
        )
    )
