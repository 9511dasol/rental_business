"""계약 입출력 스키마.

여기의 제약은 DB의 CHECK 제약과 같은 값을 쓴다(기획서 §8.3). 한쪽만 고치면
Pydantic은 통과시키고 DB가 거부해서 500으로 떨어진다.

같은 호실의 계약 기간 겹침은 아직 막지 않는다. 허용 여부가 §10 미결이다.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import LeaseStatus, LeaseType, VatMode
from app.schemas.common import NoNullPatch, Won

JEONSE_TERMS_ERROR = "전세 계약은 월세가 0원이고 보증금이 0원보다 커야 합니다."


def check_jeonse_terms(lease_type: LeaseType, monthly_rent: int, deposit: int) -> None:
    """DB CHECK ck_leases_jeonse_terms 와 같은 규칙(§3.1.6)."""
    if lease_type is LeaseType.JEONSE and (monthly_rent != 0 or deposit <= 0):
        raise ValueError(JEONSE_TERMS_ERROR)


class LeaseBase(BaseModel):
    deposit: Won
    monthly_rent: Won
    maintenance_fee: Won
    start_date: date
    end_date: date
    # 해당 월에 없는 날짜(예: 31)는 청구 생성 때 말일로 보정한다(§3.1.2).
    # 전세 계약에서는 관리비 납부일로 쓴다(§3.1.6).
    payment_day: int = Field(ge=1, le=31)
    memo: str | None = None

    @model_validator(mode="after")
    def _check_period(self):
        if self.end_date < self.start_date:
            raise ValueError("종료일이 시작일보다 빠를 수 없습니다.")
        return self


class LeaseCreate(LeaseBase):
    unit_id: uuid.UUID
    tenant_id: uuid.UUID
    lease_type: LeaseType = LeaseType.MONTHLY
    # 비워 두면 상가 건물이 아닐 때만 NONE 으로 채운다. 상가 건물은 반드시 골라야 한다
    # (기본값을 '별도'로 두면 간이과세 임대인의 청구가 10% 부풀어 자동 생성된다, §3.1.5).
    rent_vat_mode: VatMode | None = None
    maintenance_vat_mode: VatMode | None = None
    # 모델 기본값은 DRAFT지만 API로 계약을 등록하는 시점은 보통 실제 계약이다.
    # 초안으로 두려면 명시적으로 DRAFT를 보낸다.
    status: LeaseStatus = LeaseStatus.ACTIVE
    # 갱신이면 이전 계약. 이전 계약의 보유 보증금이 자동으로 넘어온다(§3.1.6).
    previous_lease_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _check_type(self):
        check_jeonse_terms(self.lease_type, self.monthly_rent, self.deposit)
        return self


class LeaseUpdate(NoNullPatch):
    """PATCH용. 이미 수납된 과거 청구를 임의로 덮어쓰지 않는다(§5.4).

    계약 유형은 바꿀 수 없다. 전세를 월세로 바꾸는 것은 갱신으로 새 계약을 만든다(§3.1.6).
    부가세 설정을 바꾸면 그 뒤에 생기는 청구부터 적용된다(§3.1.5).
    """

    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset({"memo"})

    deposit: Won | None = None
    monthly_rent: Won | None = None
    maintenance_fee: Won | None = None
    start_date: date | None = None
    end_date: date | None = None
    payment_day: int | None = Field(default=None, ge=1, le=31)
    rent_vat_mode: VatMode | None = None
    maintenance_vat_mode: VatMode | None = None
    status: LeaseStatus | None = None
    memo: str | None = None


class LeaseRead(LeaseBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    unit_id: uuid.UUID
    tenant_id: uuid.UUID
    lease_type: LeaseType
    rent_vat_mode: VatMode
    maintenance_vat_mode: VatMode
    status: LeaseStatus
    previous_lease_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ExpiringLease(BaseModel):
    """계약 만기 목록의 한 줄(§3.1.6). 돌려줄 보증금을 미리 준비하게 하려는 목록이다."""

    lease_id: uuid.UUID
    lease_type: LeaseType
    status: LeaseStatus
    end_date: date
    # 오늘부터 만기일까지 남은 날. 지났으면 음수.
    days_left: int
    # 계약에 적은 보증금과, 기록으로 계산한 보유 보증금. 다르면 함께 보여 준다.
    deposit: int
    held_deposit: int
    deposit_mismatch: bool
    # 끝났거나 취소됐는데 보유 보증금이 남은 계약.
    deposit_outstanding: bool

    unit_id: uuid.UUID
    unit_label: str
    building_id: uuid.UUID
    building_name: str
    tenant_id: uuid.UUID
    tenant_name: str
