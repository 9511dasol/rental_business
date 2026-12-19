"""보증금 기록 입출력 스키마. 기획서 §3.1.6."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.enums import DEPOSIT_KIND_DIRECTION, DepositDirection, DepositEntryKind
from app.schemas.common import PositiveWon

# 사용자가 직접 만들 수 없는 종류. 갱신할 때 서버가 짝으로 만든다.
AUTO_KINDS = {DepositEntryKind.TRANSFER_IN, DepositEntryKind.TRANSFER_OUT}


class DepositEntryCreate(BaseModel):
    kind: DepositEntryKind
    amount: PositiveWon
    # OTHER 일 때만 보낸다. 나머지 종류는 방향이 정해져 있다.
    direction: DepositDirection | None = None
    due_date: date | None = None
    # 비워 두면 예정 기록이다.
    occurred_on: date | None = None
    memo: str | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.kind in AUTO_KINDS:
            raise ValueError("넘김·넘겨받음 기록은 갱신 계약을 만들 때 자동으로 생깁니다.")
        fixed = DEPOSIT_KIND_DIRECTION[self.kind]
        if fixed is None:
            if self.direction is None:
                raise ValueError("'기타' 기록은 받았는지 돌려줬는지(direction)를 골라야 합니다.")
        elif self.direction is not None and self.direction is not fixed:
            raise ValueError(f"{self.kind.value} 기록의 방향은 {fixed.value} 입니다.")
        else:
            self.direction = fixed
        if self.occurred_on is None and self.due_date is None:
            raise ValueError("실제 날짜(occurred_on)나 예정일(due_date) 중 하나는 있어야 합니다.")
        return self


class DepositEntryUpdate(BaseModel):
    """예정 기록에 실제 날짜를 채우거나 날짜·메모를 고친다. 금액·종류가 틀렸으면 취소하고
    다시 넣는다(수납과 같은 방식)."""

    due_date: date | None = None
    occurred_on: date | None = None
    memo: str | None = None


class DepositEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    lease_id: uuid.UUID
    counterpart_id: uuid.UUID | None
    kind: DepositEntryKind
    direction: DepositDirection
    amount: int
    due_date: date | None
    occurred_on: date | None
    memo: str | None
    canceled_at: datetime | None
    canceled_reason: str | None
    created_at: datetime
    updated_at: datetime


class DepositSummary(BaseModel):
    """계약 한 건의 보증금 현황. 모두 취소하지 않은 기록만 센다."""

    lease_id: uuid.UUID
    # 계약에 적은 보증금
    deposit: int
    # 실제로 받은 합계 - 돌려준 합계
    held: int
    received: int
    returned: int
    # 실제 날짜가 없는 예정 기록
    planned_in: int
    planned_out: int
    # 계약 보증금과 보유 보증금이 다르다. 등록 전에 받은 보증금을 아직 안 넣었거나,
    # 잔금을 아직 다 받지 않았거나, 돌려줬다는 뜻이다.
    mismatch: bool
    entries: list[DepositEntryRead]
