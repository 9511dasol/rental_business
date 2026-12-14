"""건물 입출력 스키마.

응답에 owner_id를 담지 않는다. 항상 요청자 본인이므로 의미가 없고,
내보내지 않는 편이 안전하다.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import BuildingType


class BuildingBase(BaseModel):
    type: BuildingType
    name: str = Field(min_length=1, max_length=100)
    address: str = Field(min_length=1, max_length=300)
    # DB의 CHECK 제약과 같은 범위를 쓴다. 한쪽만 바꾸면 500으로 떨어진다.
    built_year: int | None = Field(default=None, ge=1900, le=2200)
    parking_count: int | None = Field(default=None, ge=0)
    memo: str | None = None


class BuildingCreate(BuildingBase):
    pass


class BuildingUpdate(BaseModel):
    """PATCH용. 보낸 필드만 바꾼다."""

    type: BuildingType | None = None
    name: str | None = Field(default=None, min_length=1, max_length=100)
    address: str | None = Field(default=None, min_length=1, max_length=300)
    built_year: int | None = Field(default=None, ge=1900, le=2200)
    parking_count: int | None = Field(default=None, ge=0)
    memo: str | None = None


class BuildingRead(BuildingBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class BuildingWithCounts(BuildingRead):
    """건물 목록 카드용(기획서 §5.2).

    금액 집계(청구·수납·연체)는 Charge가 생기는 §9 5번 단계 이후에 붙인다.
    """

    unit_count: int
    occupied_count: int
    vacant_count: int
