"""수취 계좌와 수집된 입금 자료. 기획서 §6.

BankTransaction 은 '들어왔다고 수집된 자료'일 뿐 확정된 수납이 아니다.
관리자가 확인해 Receipt 로 확정하는 단계를 거친다(§6.2). 알림/문자 경로는
누락과 중복이 있을 수 있으므로 거래내역 대조가 필요한 수집 자료로 취급한다(§6.1).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, Won, owner_fk, uuid_pk
from app.models.enums import BankTxReviewStatus, BankTxSource, pg_enum


class BankAccount(Base, TimestampMixin):
    """수취 계좌. 전체 계좌번호는 저장하지 않고 마스킹된 값만 둔다."""

    __tablename__ = "bank_accounts"
    __table_args__ = (UniqueConstraint("id", "owner_id"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = owner_fk()

    label: Mapped[str] = mapped_column(String(100))
    bank_code: Mapped[str | None] = mapped_column(String(10))
    masked_account: Mapped[str] = mapped_column(String(50))


class BankTransaction(Base, TimestampMixin):
    """수집된 입금 1건."""

    __tablename__ = "bank_transactions"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(
            ["bank_account_id", "owner_id"],
            ["bank_accounts.id", "bank_accounts.owner_id"],
            ondelete="RESTRICT",
        ),
        # §8.3 중복 방지. 같은 알림을 두 번 받아도 수납이 늘지 않게 하는 1차 방어선.
        UniqueConstraint("bank_account_id", "dedup_key"),
        # 은행이 주는 원천 거래 ID 가 있으면 그것이 더 강한 근거다.
        # NULL 끼리는 충돌하지 않으므로 알림 경로에는 영향이 없다.
        UniqueConstraint("bank_account_id", "external_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_bank_transactions_owner_review", "owner_id", "review_status", "received_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    bank_account_id: Mapped[uuid.UUID] = mapped_column(index=True)

    source: Mapped[BankTxSource] = mapped_column(pg_enum(BankTxSource, "bank_tx_source"))
    external_id: Mapped[str | None] = mapped_column(String(120))
    received_at: Mapped[datetime]
    amount: Mapped[Won]
    sender_name: Mapped[str | None] = mapped_column(String(100))
    # 알림/문자 원문. 매칭 근거를 사람이 다시 확인할 수 있어야 한다(§6.3 검토 화면).
    raw_message: Mapped[str | None] = mapped_column(Text)

    # 원천 ID 가 없을 때 쓰는 중복 판정 키. 계좌·시각·금액·입금자 등을 조합해
    # 애플리케이션이 만든다. 같은 이름·금액·시각만으로 서로 다른 실제 입금을
    # 무조건 합치지 않도록 키 생성 규칙은 신중히 정한다(§8.3).
    dedup_key: Mapped[str] = mapped_column(String(200))

    review_status: Mapped[BankTxReviewStatus] = mapped_column(
        pg_enum(BankTxReviewStatus, "bank_tx_review_status"),
        default=BankTxReviewStatus.UNREVIEWED,
    )
