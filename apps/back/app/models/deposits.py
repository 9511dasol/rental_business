"""보증금 기록. 기획서 §3.1.6 (결정 D-045).

앱은 보증금을 받거나 맡거나 돌려주지 않는다. 임대인 계좌에서 일어난 일을 기록만 한다.
보증금은 청구·수납(Charge·Receipt)과 섞지 않는다. 수납 합계, 미수액, 임대수입 합산에
들어가면 안 되기 때문이다.

보유 보증금 = 취소하지 않았고 실제 날짜가 있는 기록 중 IN 합계 - OUT 합계.
실제 날짜(occurred_on)가 없는 기록은 '받을 예정 / 돌려줄 예정'이다.

잘못 넣은 기록은 지우지 않고 canceled_at 을 채운다(수납·배분과 같은 방식).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, Won, uuid_pk
from app.models.enums import DepositDirection, DepositEntryKind, pg_enum


class DepositEntry(Base, TimestampMixin):
    __tablename__ = "deposit_entries"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(
            ["lease_id", "owner_id"], ["leases.id", "leases.owner_id"], ondelete="RESTRICT"
        ),
        # 갱신 때 자동으로 만드는 '넘김 / 넘겨받음' 짝. 한쪽을 취소하면 다른 쪽도 취소한다.
        # ON DELETE SET NULL 은 복합 키의 owner_id 까지 비우므로 쓰지 않는다. 짝이 걸린 기록을
        # 지울 때는 계약 삭제 쪽에서 counterpart_id 를 먼저 비운다(routers/leases.py).
        ForeignKeyConstraint(
            ["counterpart_id", "owner_id"],
            ["deposit_entries.id", "deposit_entries.owner_id"],
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("occurred_on IS NOT NULL OR due_date IS NOT NULL", name="has_date"),
        # 종류와 방향이 어긋나지 않게 한다. OTHER 만 어느 쪽이든 된다.
        CheckConstraint(
            "(kind IN ('PRIOR', 'DOWN_PAYMENT', 'INTERIM', 'BALANCE', 'INCREASE', 'TRANSFER_IN')"
            " AND direction = 'IN')"
            " OR (kind IN ('DECREASE_REFUND', 'FINAL_REFUND', 'TRANSFER_OUT')"
            " AND direction = 'OUT')"
            " OR kind = 'OTHER'",
            name="kind_direction",
        ),
        Index("ix_deposit_entries_owner_lease", "owner_id", "lease_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    # 조회는 항상 (owner_id, lease_id) 로 한다. 아래 복합 인덱스가 owner_id 단독 조회도 덮는다.
    owner_id: Mapped[uuid.UUID]
    lease_id: Mapped[uuid.UUID]
    counterpart_id: Mapped[uuid.UUID | None]

    kind: Mapped[DepositEntryKind] = mapped_column(pg_enum(DepositEntryKind, "deposit_entry_kind"))
    direction: Mapped[DepositDirection] = mapped_column(
        pg_enum(DepositDirection, "deposit_direction")
    )
    amount: Mapped[Won]

    # 받을 예정일 / 돌려줄 예정일.
    due_date: Mapped[date | None]
    # 실제로 오간 날. 비어 있으면 예정 기록이다.
    occurred_on: Mapped[date | None]
    memo: Mapped[str | None] = mapped_column(Text)

    canceled_at: Mapped[datetime | None]
    canceled_reason: Mapped[str | None] = mapped_column(Text)
