"""임차인 입출력 스키마."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

# 사업자등록번호 검증번호 가중치. 앞 9자리에 곱하고, 9번째 자리 × 5 의 십의 자리를 더한다.
_BRN_WEIGHTS = (1, 3, 7, 1, 3, 7, 1, 3, 5)


def is_valid_business_reg_no(digits: str) -> bool:
    """10자리 숫자의 마지막 자리가 검증번호와 맞는지 본다. 실재 여부는 확인하지 않는다."""
    if not re.fullmatch(r"[0-9]{10}", digits):
        return False
    nums = [int(c) for c in digits]
    total = sum(n * w for n, w in zip(nums[:9], _BRN_WEIGHTS, strict=True))
    total += nums[8] * 5 // 10
    return (10 - total % 10) % 10 == nums[9]


def _normalize_business_reg_no(value: str | None) -> str | None:
    """'123-45-67890' 처럼 하이픈·공백이 섞여 와도 숫자 10자리로 저장한다(DB CHECK 와 같은 형식)."""
    if value is None:
        return None
    digits = re.sub(r"[\s-]", "", value)
    if digits == "":
        return None
    if not is_valid_business_reg_no(digits):
        raise ValueError("사업자등록번호 형식이 올바르지 않습니다(숫자 10자리, 검증번호 확인).")
    return digits


BusinessRegNo = Annotated[str | None, AfterValidator(_normalize_business_reg_no)]


class TenantBase(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    memo: str | None = None
    # 상가 임차인(사업자). 세금계산서 발행 대상 목록에 쓴다(§3.1.5). 주민번호는 받지 않는다.
    business_name: str | None = Field(default=None, max_length=100)
    business_reg_no: BusinessRegNo = Field(default=None, max_length=20)


class TenantCreate(TenantBase):
    pass


class TenantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    memo: str | None = None
    business_name: str | None = Field(default=None, max_length=100)
    business_reg_no: BusinessRegNo = Field(default=None, max_length=20)


class TenantRead(TenantBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
