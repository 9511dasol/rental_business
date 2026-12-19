"""청구 · 수납 · 배분. 기획서 §5.5, §8.1 (결정 D-008).

한 건의 입금이 여러 청구로 쪼개지고, 한 청구가 여러 번에 나눠 들어오므로
Charge(청구) / Receipt(수납) / PaymentAllocation(배분) 을 분리한다.

중요: 청구의 '예정 / 부분 납부 / 완료 / 연체' 상태는 컬럼으로 저장하지 않는다.
§3.1.3 과 §8.3 에 따라 납기와 유효 배분액 합계로 조회 시점에 산출한다.
저장하면 배분이 추가/취소될 때마다 동기화가 어긋난다. 취소는 파생값이 아니므로
canceled_at 으로만 보관한다.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, Won, owner_fk, uuid_pk
from app.models.enums import ChargeType, ReceiptMethod, VatMode, pg_enum


class Charge(Base, TimestampMixin):
    """월별 청구. 월세와 관리비를 각각 1건으로 만든다(§3.1.1)."""

    __tablename__ = "charges"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(
            ["lease_id", "owner_id"], ["leases.id", "leases.owner_id"], ondelete="RESTRICT"
        ),
        # §3.1.1 멱등성: 같은 계약/월/종류로 중복 생성되지 않는다.
        # 청구 생성을 몇 번 다시 돌려도 금액이 늘지 않는 근거가 이 제약이다.
        UniqueConstraint("lease_id", "billing_month", "type"),
        CheckConstraint("amount >= 0", name="amount_nonneg"),
        CheckConstraint(
            "billing_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="billing_month_format"
        ),
        # §3.1.5 부가세액은 청구 금액(부가세 포함 합계) 안에 들어 있다.
        CheckConstraint("vat_amount >= 0 AND vat_amount <= amount", name="vat_within_amount"),
        CheckConstraint("vat_mode <> 'NONE' OR vat_amount = 0", name="vat_none_is_zero"),
        # 대시보드의 월별 집계와 연체 조회용.
        Index("ix_charges_owner_month", "owner_id", "billing_month"),
        Index("ix_charges_owner_due", "owner_id", "due_date"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    lease_id: Mapped[uuid.UUID] = mapped_column(index=True)

    # 'YYYY-MM'. 월은 날짜가 아니므로 DATE 로 두지 않는다. 문자열이면 시간대 문제가 없고
    # 사전순 정렬이 곧 시간순 정렬이다.
    billing_month: Mapped[str] = mapped_column(String(7))
    type: Mapped[ChargeType] = mapped_column(pg_enum(ChargeType, "charge_type"))
    # 부가세 포함 합계. 잔액·배분·매칭은 모두 이 금액 기준이다(§3.1.5).
    amount: Mapped[Won]
    # amount 안에 든 부가세. 공급가 = amount - vat_amount.
    vat_amount: Mapped[Won] = mapped_column(default=0, server_default=text("0"))
    # 이 청구를 만들 때의 부가세 방식. 금액을 고치면 이 방식으로 부가세를 다시 나눈다.
    # 계약의 설정이 나중에 바뀌어도 이미 만든 청구의 방식은 그대로다.
    vat_mode: Mapped[VatMode] = mapped_column(
        pg_enum(VatMode, "vat_mode"), default=VatMode.NONE, server_default=VatMode.NONE.value
    )
    due_date: Mapped[date]
    # 첫 달/마지막 달 일할 계산 여부(§3.1.2). 화면에서 '일할'을 표시하고,
    # 금액이 계약 금액과 달라도 오류가 아님을 구분하는 근거가 된다.
    is_prorated: Mapped[bool] = mapped_column(default=False)

    canceled_at: Mapped[datetime | None]
    canceled_reason: Mapped[str | None] = mapped_column(Text)
    memo: Mapped[str | None] = mapped_column(Text)

    allocations: Mapped[list[PaymentAllocation]] = relationship(
        back_populates="charge", viewonly=True
    )


class Receipt(Base, TimestampMixin):
    """실제로 들어온 돈 한 건. 수동 입력이거나 BankTransaction 에서 확정된 것이다.

    전액이 배분될 필요는 없다. 초과 입금은 미배분으로 남기고 관리자가 처리한다(§3.1.3).
    """

    __tablename__ = "receipts"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(
            ["bank_transaction_id", "owner_id"],
            ["bank_transactions.id", "bank_transactions.owner_id"],
            ondelete="RESTRICT",
        ),
        # 은행 거래 1건이 수납 2건으로 중복 확정되는 것을 막는다(§6.3).
        # NULL 은 서로 충돌하지 않으므로 수동 수납에는 영향이 없다.
        UniqueConstraint("bank_transaction_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_receipts_owner_received", "owner_id", "received_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = owner_fk()
    bank_transaction_id: Mapped[uuid.UUID | None]

    # 실제 입금 '시각'. 납기 같은 업무 날짜(date)와 구분한다(§8.3).
    received_at: Mapped[datetime]
    amount: Mapped[Won]
    method: Mapped[ReceiptMethod] = mapped_column(pg_enum(ReceiptMethod, "receipt_method"))
    payer_name: Mapped[str | None] = mapped_column(String(100))
    memo: Mapped[str | None] = mapped_column(Text)

    # 수납 자체를 무효화한 경우. 행은 지우지 않는다.
    voided_at: Mapped[datetime | None]
    voided_reason: Mapped[str | None] = mapped_column(Text)

    allocations: Mapped[list[PaymentAllocation]] = relationship(
        back_populates="receipt", viewonly=True
    )


class PaymentAllocation(Base):
    """수납액을 청구에 배분한 기록. 추가만 하고 수정/삭제하지 않는다.

    취소는 행을 지우지 않고 reversed_at 을 채운다. 잔액 계산에서는 제외되지만
    '이전에 이렇게 처리했다'는 이력은 남는다(§3.1.3, §6.3).

    복합 외래키 덕분에 서로 다른 소유자의 수납과 청구를 엮는 것이 구조적으로 불가능하다.
    """

    __tablename__ = "payment_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["receipt_id", "owner_id"], ["receipts.id", "receipts.owner_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["charge_id", "owner_id"], ["charges.id", "charges.owner_id"], ondelete="RESTRICT"
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_payment_allocations_charge", "charge_id"),
        Index("ix_payment_allocations_receipt", "receipt_id"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    receipt_id: Mapped[uuid.UUID]
    charge_id: Mapped[uuid.UUID]

    amount: Mapped[Won]

    reversed_at: Mapped[datetime | None]
    reversed_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    charge: Mapped[Charge] = relationship(back_populates="allocations", viewonly=True)
    receipt: Mapped[Receipt] = relationship(back_populates="allocations", viewonly=True)
