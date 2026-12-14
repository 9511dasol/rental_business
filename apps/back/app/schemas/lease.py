"""계약 입출력 스키마.

여기의 제약은 DB의 CHECK 제약과 같은 값을 쓴다(기획서 §8.3). 한쪽만 고치면
Pydantic은 통과시키고 DB가 거부해서 500으로 떨어진다.

같은 호실의 계약 기간 겹침은 아직 막지 않는다. 허용 여부가 §10 미결이다.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import LeaseStatus


class LeaseBase(BaseModel):
    deposit: int = Field(ge=0)
    monthly_rent: int = Field(ge=0)
    maintenance_fee: int = Field(ge=0)
    start_date: date
    end_date: date
    # 해당 월에 없는 날짜(예: 31)는 청구 생성 때 말일로 보정한다(§3.1.2).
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
    # 모델 기본값은 DRAFT지만 API로 계약을 등록하는 시점은 보통 실제 계약이다.
    # 초안으로 두려면 명시적으로 DRAFT를 보낸다.
    status: LeaseStatus = LeaseStatus.ACTIVE
    previous_lease_id: uuid.UUID | None = None


class LeaseUpdate(BaseModel):
    """PATCH용. 이미 수납된 과거 청구를 임의로 덮어쓰지 않는다(§5.4)."""

    deposit: int | None = Field(default=None, ge=0)
    monthly_rent: int | None = Field(default=None, ge=0)
    maintenance_fee: int | None = Field(default=None, ge=0)
    start_date: date | None = None
    end_date: date | None = None
    payment_day: int | None = Field(default=None, ge=1, le=31)
    status: LeaseStatus | None = None
    memo: str | None = None


class LeaseRead(LeaseBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    unit_id: uuid.UUID
    tenant_id: uuid.UUID
    status: LeaseStatus
    previous_lease_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
