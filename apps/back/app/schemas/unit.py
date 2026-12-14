"""호실 입출력 스키마.

공실의 희망 조건(asking_*)과 실제 계약 금액은 다른 개념이다. 실제 금액은
Lease에만 있고 여기에는 들어오지 않는다(기획서 §5.3).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class UnitBase(BaseModel):
    label: str = Field(min_length=1, max_length=30)
    floor: int | None = None
    area_m2: Decimal | None = Field(default=None, ge=0, max_digits=7, decimal_places=2)
    memo: str | None = None

    vacancy_started_at: date | None = None
    asking_deposit: int | None = Field(default=None, ge=0)
    asking_rent: int | None = Field(default=None, ge=0)
    asking_maintenance_fee: int | None = Field(default=None, ge=0)


class UnitCreate(UnitBase):
    pass


class UnitUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=30)
    floor: int | None = None
    area_m2: Decimal | None = Field(default=None, ge=0, max_digits=7, decimal_places=2)
    memo: str | None = None

    vacancy_started_at: date | None = None
    asking_deposit: int | None = Field(default=None, ge=0)
    asking_rent: int | None = Field(default=None, ge=0)
    asking_maintenance_fee: int | None = Field(default=None, ge=0)


class UnitRead(UnitBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    building_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
