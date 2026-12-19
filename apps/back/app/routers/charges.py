"""청구 API. 기획서 §3.1, §5.5.

청구는 사용자가 만들지 않는다. 목록을 조회할 때 이번 달까지 빠진 청구가 자동으로
생긴다. 그래서 생성 엔드포인트가 없다. 삭제도 없다. 잘못된 청구는 사유를 남기고 취소한다.

규칙과 조회는 services/charges.py 에 있다. 여기서는 요청을 받아 서비스를 부른다.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.security import CurrentUserId
from app.schemas.billing import ChargeDetail, ChargeRead, ChargeUpdate, ReasonIn
from app.services import charges as charge_service
from app.services.billing_rules import MONTH_PATTERN, ChargeState, today_in

router = APIRouter(prefix="/charges", tags=["charges"])

MonthQuery = Annotated[
    str | None, Query(pattern=MONTH_PATTERN.pattern, description="청구 월 'YYYY-MM'")
]


def _today() -> date:
    return today_in(get_settings().app_timezone)


@router.get("", response_model=list[ChargeRead])
async def list_charges(
    session: SessionDep,
    owner_id: CurrentUserId,
    month: MonthQuery = None,
    building_id: Annotated[uuid.UUID | None, Query()] = None,
    lease_id: Annotated[uuid.UUID | None, Query()] = None,
    state: Annotated[ChargeState | None, Query(description="산출 상태 필터")] = None,
    overdue: Annotated[bool | None, Query(description="true면 연체만")] = None,
    include_canceled: Annotated[bool, Query()] = False,
) -> list[ChargeRead]:
    """청구 목록. 호출할 때마다 이번 달까지 빠진 청구를 먼저 채운다.

    month 를 비우면 전체 기간이다. 미수·연체 목록은 `?overdue=true` 처럼 월 없이 본다.
    """
    filters = charge_service.ChargeFilters(
        month=month,
        building_id=building_id,
        lease_id=lease_id,
        state=state,
        overdue=overdue,
        include_canceled=include_canceled,
    )
    return await charge_service.list_charges(
        session, owner_id, filters, today=_today(), tz_name=get_settings().app_timezone
    )


@router.get("/{charge_id}", response_model=ChargeDetail)
async def get_charge(
    charge_id: uuid.UUID, session: SessionDep, owner_id: CurrentUserId
) -> ChargeDetail:
    return await charge_service.charge_detail(session, owner_id, charge_id, today=_today())


@router.patch("/{charge_id}", response_model=ChargeDetail)
async def update_charge(
    charge_id: uuid.UUID,
    payload: ChargeUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ChargeDetail:
    """금액·메모 수정. 금액은 배분 합계보다 낮출 수 없고, 부가세는 다시 나뉜다."""
    changes = payload.model_dump(exclude_unset=True)
    await charge_service.update_charge(session, owner_id, charge_id, changes)
    return await charge_service.charge_detail(session, owner_id, charge_id, today=_today())


@router.post("/{charge_id}/cancel", response_model=ChargeDetail)
async def cancel_charge(
    charge_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ChargeDetail:
    """청구 취소. 유효한 배분이 남아 있으면 거부한다. 배분을 먼저 취소해야 잔액이 정리된다."""
    await charge_service.cancel_charge(session, owner_id, charge_id, payload.reason)
    return await charge_service.charge_detail(session, owner_id, charge_id, today=_today())
