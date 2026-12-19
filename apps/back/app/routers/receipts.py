"""수납·배분 API. 기획서 §3.1.3, §5.5, §8.3.

이력 보존: 배분은 취소(reverse), 수납은 무효화(void)만 한다. 삭제 엔드포인트가 없다.
규칙과 잠금은 services/receipts.py 에 있다. 여기서는 요청을 받아 서비스를 부른다.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.security import CurrentUserId
from app.models import PaymentAllocation
from app.schemas.billing import (
    AllocationIn,
    AllocationRead,
    ReasonIn,
    ReceiptCreate,
    ReceiptDetail,
    ReceiptRead,
    ReceiptUpdate,
)
from app.services import receipts as receipt_service
from app.services.billing_rules import MONTH_PATTERN

router = APIRouter(prefix="/receipts", tags=["receipts"])
allocations_router = APIRouter(prefix="/allocations", tags=["receipts"])


@router.get("", response_model=list[ReceiptRead])
async def list_receipts(
    session: SessionDep,
    owner_id: CurrentUserId,
    month: Annotated[
        str | None,
        Query(pattern=MONTH_PATTERN.pattern, description="입금 월 'YYYY-MM' (Asia/Seoul 기준)"),
    ] = None,
    unallocated: Annotated[bool, Query(description="true면 미배분 금액이 남은 것만")] = False,
    include_voided: Annotated[bool, Query()] = False,
) -> list[ReceiptRead]:
    """수납 목록. 최근 입금 순."""
    return await receipt_service.list_receipts(
        session,
        owner_id,
        month=month,
        unallocated=unallocated,
        include_voided=include_voided,
        tz_name=get_settings().app_timezone,
    )


@router.post("", response_model=ReceiptDetail, status_code=status.HTTP_201_CREATED)
async def create_receipt(
    payload: ReceiptCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """입금 기록. allocations 를 함께 보내면 같은 트랜잭션에서 배분까지 한다.

    배분 검사에 실패하면 입금 기록도 남지 않는다(요청 전체가 롤백된다).
    """
    receipt_id = await receipt_service.create_receipt(session, owner_id, payload)
    return await receipt_service.receipt_detail(session, owner_id, receipt_id)


@router.get("/{receipt_id}", response_model=ReceiptDetail)
async def get_receipt(
    receipt_id: uuid.UUID, session: SessionDep, owner_id: CurrentUserId
) -> ReceiptDetail:
    return await receipt_service.receipt_detail(session, owner_id, receipt_id)


@router.patch("/{receipt_id}", response_model=ReceiptDetail)
async def update_receipt(
    receipt_id: uuid.UUID,
    payload: ReceiptUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """입금 시각·방법·입금자·메모 수정. 금액은 고치지 않는다."""
    changes = payload.model_dump(exclude_unset=True)
    await receipt_service.update_receipt(session, owner_id, receipt_id, changes)
    return await receipt_service.receipt_detail(session, owner_id, receipt_id)


@router.post("/{receipt_id}/allocations", response_model=ReceiptDetail)
async def add_allocations(
    receipt_id: uuid.UUID,
    payload: list[AllocationIn],
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """기존 입금의 미배분 금액을 청구에 붙인다."""
    await receipt_service.add_allocations(session, owner_id, receipt_id, payload)
    return await receipt_service.receipt_detail(session, owner_id, receipt_id)


@router.post("/{receipt_id}/void", response_model=ReceiptDetail)
async def void_receipt(
    receipt_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """잘못 기록한 입금을 무효화한다. 남아 있는 배분도 같은 사유로 함께 취소된다."""
    await receipt_service.void_receipt(session, owner_id, receipt_id, payload.reason)
    return await receipt_service.receipt_detail(session, owner_id, receipt_id)


@allocations_router.post("/{allocation_id}/reverse", response_model=AllocationRead)
async def reverse_allocation(
    allocation_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> PaymentAllocation:
    """배분 취소. 행은 남기고 reversed_at 만 채운다. 청구 잔액은 즉시 복구된다(§3.1.3)."""
    return await receipt_service.reverse_allocation(
        session, owner_id, allocation_id, payload.reason
    )
