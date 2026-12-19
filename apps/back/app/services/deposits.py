"""보증금 합계와 갱신 때의 넘김. 기획서 §3.1.6 (결정 D-045).

보증금은 청구·수납과 섞지 않는다. 여기서 만드는 숫자는 수납 합계나 임대수입 합산에
들어가지 않는다.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DepositEntry, Lease
from app.models.enums import DepositDirection, DepositEntryKind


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


async def deposit_totals(
    session: AsyncSession, owner_id: uuid.UUID, lease_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, DepositTotals]:
    """계약별 보증금 합계. 취소한 기록은 뺀다. 기록이 없는 계약은 0으로 채운다."""
    ids = list(lease_ids)
    if not ids:
        return {}

    def total(direction: DepositDirection, *, occurred: bool):
        happened = (
            DepositEntry.occurred_on.is_not(None)
            if occurred
            else DepositEntry.occurred_on.is_(None)
        )
        return func.coalesce(
            func.sum(
                case(
                    (happened & (DepositEntry.direction == direction), DepositEntry.amount),
                    else_=0,
                )
            ),
            0,
        )

    rows = await session.execute(
        select(
            DepositEntry.lease_id,
            total(DepositDirection.IN, occurred=True),
            total(DepositDirection.OUT, occurred=True),
            total(DepositDirection.IN, occurred=False),
            total(DepositDirection.OUT, occurred=False),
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


async def transfer_on_renewal(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    previous: Lease,
    new: Lease,
    on: date,
) -> int:
    """갱신 계약을 만들 때 이전 계약의 보유 보증금을 새 계약으로 넘긴다.

    이전 계약에 '새 계약으로 넘김'(OUT), 새 계약에 '이전 계약에서 넘겨받음'(IN)을 같은
    금액으로 만들고 서로를 counterpart_id 로 잇는다. 그러면 이전 계약의 보유 보증금이 0이
    되고, 새 계약은 넘겨받은 금액에서 시작한다. 실제로 오간 차액(증액분, 감액 반환)은
    사용자가 따로 적는다. 넘긴 금액을 돌려준다(보유 보증금이 0이면 아무것도 만들지 않는다).

    두 행이 서로를 참조하므로 하나를 먼저 넣고, 다른 하나를 넣은 뒤 첫 행을 갱신한다.
    (FK 는 문장마다 바로 검사된다)
    """
    held = (await deposit_totals(session, owner_id, [previous.id]))[previous.id].held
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
