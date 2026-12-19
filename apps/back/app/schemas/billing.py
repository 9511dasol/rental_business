"""청구 · 수납 · 배분 입출력 스키마. 기획서 §3.1, §5.5.

응답의 상태 필드(allocated_amount, balance, state, overdue)는 DB 컬럼이 아니라
조회 시점에 산출한 값이다(결정 D-019).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, ClassVar
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.models.enums import ChargeType, ReceiptMethod, VatMode
from app.schemas.common import NoNullPatch, PositiveWon, Won
from app.services.billing_rules import ChargeState


def _with_business_tz(value: datetime) -> datetime:
    """시간대 없이 들어온 입금 시각은 업무 시간대(Asia/Seoul)로 본다(§8.3).

    서버가 UTC로 돌고 있을 때 '12월 1일 00:30 입금'이 11월로 집계되는 것을 막는다.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=ZoneInfo(get_settings().app_timezone))
    return value


BusinessDateTime = Annotated[datetime, AfterValidator(_with_business_tz)]


class ReasonIn(BaseModel):
    """취소·무효화 사유. 이력으로 남으므로 비워둘 수 없다(§6.3)."""

    reason: str = Field(min_length=1, max_length=500)


# ---------------------------------------------------------------------------
# 배분
# ---------------------------------------------------------------------------


class AllocationIn(BaseModel):
    charge_id: uuid.UUID
    amount: PositiveWon


class AllocationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    receipt_id: uuid.UUID
    charge_id: uuid.UUID
    amount: int
    reversed_at: datetime | None
    reversed_reason: str | None
    created_at: datetime


# ---------------------------------------------------------------------------
# 청구
# ---------------------------------------------------------------------------


class ChargeRead(BaseModel):
    id: uuid.UUID
    lease_id: uuid.UUID
    billing_month: str
    type: ChargeType
    # 부가세 포함 합계. 잔액·배분은 이 금액 기준이다(§3.1.5).
    amount: int
    supply_amount: int
    vat_amount: int
    vat_mode: VatMode
    due_date: date
    is_prorated: bool
    canceled_at: datetime | None
    canceled_reason: str | None
    memo: str | None
    created_at: datetime
    updated_at: datetime

    # 산출값
    allocated_amount: int
    balance: int
    state: ChargeState
    overdue: bool

    # 목록 화면에서 따로 조회하지 않도록 함께 싣는다(§5.3, §5.5).
    unit_id: uuid.UUID
    unit_label: str
    building_id: uuid.UUID
    building_name: str
    tenant_id: uuid.UUID
    tenant_name: str


class ChargeDetail(ChargeRead):
    """배분 이력 포함. 취소된 배분도 이력으로 함께 보여준다."""

    allocations: list[AllocationRead]


class ChargeUpdate(NoNullPatch):
    """금액·메모만 고친다. 금액은 유효한 배분 합계보다 낮출 수 없다(§3.1.1).

    금액은 부가세 포함 합계다. 부가세는 청구를 만들 때의 방식(vat_mode)으로 다시 나눈다(§3.1.5).
    """

    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset({"memo"})

    amount: Won | None = None
    memo: str | None = None


# ---------------------------------------------------------------------------
# 수납
# ---------------------------------------------------------------------------


class ReceiptCreate(BaseModel):
    received_at: BusinessDateTime
    amount: PositiveWon
    method: ReceiptMethod = ReceiptMethod.BANK_TRANSFER
    payer_name: str | None = Field(default=None, max_length=100)
    memo: str | None = None
    # 입금 기록과 배분을 한 번에 처리한다. 비워두면 전액 미배분으로 남는다.
    allocations: list[AllocationIn] = Field(default_factory=list)


class ReceiptUpdate(BaseModel):
    """금액은 고치지 않는다. 금액이 틀렸으면 무효화하고 다시 기록한다."""

    received_at: BusinessDateTime | None = None
    method: ReceiptMethod | None = None
    payer_name: str | None = Field(default=None, max_length=100)
    memo: str | None = None


class ReceiptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    received_at: datetime
    amount: int
    method: ReceiptMethod
    payer_name: str | None
    memo: str | None
    voided_at: datetime | None
    voided_reason: str | None
    created_at: datetime
    updated_at: datetime

    # 산출값. 초과 입금은 자동 이월하지 않고 미배분으로 남는다(§3.1.3).
    allocated_amount: int = 0
    unallocated_amount: int = 0


class ReceiptDetail(ReceiptRead):
    allocations: list[AllocationRead]
