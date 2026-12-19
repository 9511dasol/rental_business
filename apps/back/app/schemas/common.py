"""여러 스키마가 함께 쓰는 제약."""

from __future__ import annotations

from typing import Annotated, ClassVar

from pydantic import BaseModel, Field, model_validator

# 금액 상한: 1조 원. DB 는 BIGINT(약 9.2 × 10^18)라 더 받을 수 있지만, 부가세 '별도'로 10%를
# 더하거나 합계를 내다가 범위를 넘으면 500 이 된다. 실제 임대 금액은 이보다 훨씬 작다.
MAX_WON = 10**12

Won = Annotated[int, Field(ge=0, le=MAX_WON)]
PositiveWon = Annotated[int, Field(gt=0, le=MAX_WON)]


class NoNullPatch(BaseModel):
    """PATCH 스키마의 기반. 보내지 않은 필드는 None 으로 두되, NOT NULL 컬럼에 명시적으로
    null 을 보내면 422 로 거절한다. 그대로 두면 DB 에서 IntegrityError(409)나 비교 중
    TypeError(500)가 된다.

    NULLABLE_FIELDS 에 적은 필드만 null 로 비울 수 있다.
    """

    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _reject_null(self):
        nulled = [
            name
            for name in self.model_fields_set
            if getattr(self, name) is None and name not in self.NULLABLE_FIELDS
        ]
        if nulled:
            raise ValueError(f"비울 수 없는 항목입니다: {', '.join(sorted(nulled))}")
        return self
