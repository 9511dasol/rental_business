"""수납 기록과 배분. 기획서 §3.1.3, §5.5, §8.3.

수납(Receipt)은 실제로 들어온 돈 한 건, 배분(PaymentAllocation)은 그 돈을 어느 청구에
얼마 붙였는지다. 한 입금을 월세·관리비나 여러 달로 나눌 수 있고, 남는 돈은 미배분으로
둔다. 다음 달로 자동 이월하지 않는다.

이력 보존: 배분은 지우지 않고 reversed_at 으로 취소하며, 수납은 지우지 않고 voided_at 으로
무효화한다. 그래서 삭제 엔드포인트가 없다.

동시성: 배분을 추가할 때 수납과 대상 청구 행을 잠근 뒤 한도를 검사한다. 두 요청이 같은
청구에 동시에 배분해 청구액을 넘기는 일을 막는다(§8.3).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.security import CurrentUserId
from app.models import Charge, PaymentAllocation, Receipt
from app.schemas.billing import (
    AllocationIn,
    AllocationRead,
    ReasonIn,
    ReceiptCreate,
    ReceiptDetail,
    ReceiptRead,
    ReceiptUpdate,
)
from app.services.billing_rules import MONTH_PATTERN, month_bounds
from app.services.charges import allocated_totals

router = APIRouter(prefix="/receipts", tags=["receipts"])
allocations_router = APIRouter(prefix="/allocations", tags=["receipts"])

NOT_FOUND = "수납 기록을 찾을 수 없습니다."


def _now() -> datetime:
    return datetime.now(UTC)


async def _lock_receipt(
    session: AsyncSession, owner_id: uuid.UUID, receipt_id: uuid.UUID
) -> Receipt:
    receipt = (
        await session.scalars(
            select(Receipt)
            .where(Receipt.id == receipt_id, Receipt.owner_id == owner_id)
            .with_for_update()
        )
    ).one_or_none()
    if receipt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return receipt


async def _allocate(
    session: AsyncSession,
    owner_id: uuid.UUID,
    receipt: Receipt,
    requested: list[AllocationIn],
) -> None:
    """배분을 추가한다. receipt 는 이미 잠겨 있어야 한다.

    전부 통과하거나 전부 거부한다. 일부만 들어가면 사용자가 무엇이 반영됐는지 알 수 없다.
    """
    if not requested:
        return
    if receipt.voided_at is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="무효화된 수납에는 배분할 수 없습니다."
        )

    charge_ids = [item.charge_id for item in requested]
    if len(set(charge_ids)) != len(charge_ids):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="같은 청구가 두 번 들어 있습니다. 한 줄로 합쳐 주세요.",
        )

    # 교착을 피하려고 항상 같은 순서(id)로 잠근다.
    charges = {
        charge.id: charge
        for charge in (
            await session.scalars(
                select(Charge)
                .where(Charge.id.in_(charge_ids), Charge.owner_id == owner_id)
                .order_by(Charge.id)
                .with_for_update()
            )
        ).all()
    }
    # 남의 청구는 '없는 청구'와 구분하지 않는다. 존재 여부가 새어나가지 않게 한다.
    missing = [cid for cid in charge_ids if cid not in charges]
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="청구를 찾을 수 없습니다.")

    canceled = [c for c in charges.values() if c.canceled_at is not None]
    if canceled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="취소된 청구에는 배분할 수 없습니다.")

    receipt_used = (await allocated_totals(session, owner_id, receipt_ids=[receipt.id]))[receipt.id]
    receipt_left = receipt.amount - receipt_used
    total_requested = sum(item.amount for item in requested)
    if total_requested > receipt_left:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=(
                f"배분하려는 금액 {total_requested:,}원이 이 수납의 미배분 잔액 "
                f"{receipt_left:,}원보다 큽니다."
            ),
        )

    charge_used = await allocated_totals(session, owner_id, charge_ids=charge_ids)
    for item in requested:
        charge = charges[item.charge_id]
        charge_left = charge.amount - charge_used[charge.id]
        if item.amount > charge_left:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                detail=(
                    f"{charge.billing_month} 청구의 잔액은 {charge_left:,}원입니다. "
                    f"{item.amount:,}원을 배분할 수 없습니다. 남는 금액은 미배분으로 두세요."
                ),
            )

    session.add_all(
        PaymentAllocation(
            owner_id=owner_id,
            receipt_id=receipt.id,
            charge_id=item.charge_id,
            amount=item.amount,
        )
        for item in requested
    )
    await session.flush()


async def _detail(
    session: AsyncSession, owner_id: uuid.UUID, receipt_id: uuid.UUID
) -> ReceiptDetail:
    receipt = (
        await session.scalars(
            select(Receipt).where(Receipt.id == receipt_id, Receipt.owner_id == owner_id)
        )
    ).one_or_none()
    if receipt is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    allocations = (
        await session.scalars(
            select(PaymentAllocation)
            .where(
                PaymentAllocation.owner_id == owner_id,
                PaymentAllocation.receipt_id == receipt_id,
            )
            .order_by(PaymentAllocation.created_at)
        )
    ).all()
    allocated = sum(a.amount for a in allocations if a.reversed_at is None)
    return ReceiptDetail(
        **_summary(receipt, allocated).model_dump(),
        allocations=[AllocationRead.model_validate(a) for a in allocations],
    )


def _summary(receipt: Receipt, allocated: int) -> ReceiptRead:
    read = ReceiptRead.model_validate(receipt)
    read.allocated_amount = allocated
    # 무효화된 수납은 배분할 돈이 없다.
    read.unallocated_amount = 0 if receipt.voided_at else receipt.amount - allocated
    return read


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
    stmt = (
        select(Receipt)
        .where(Receipt.owner_id == owner_id)
        .order_by(Receipt.received_at.desc(), Receipt.id.desc())
    )
    if month is not None:
        # 입금 시각은 timestamptz 다. 월 경계는 업무 시간대 자정으로 잡는다(§8.3).
        tz = ZoneInfo(get_settings().app_timezone)
        first, last = month_bounds(month)
        start = datetime.combine(first, time.min, tzinfo=tz)
        end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz)
        stmt = stmt.where(Receipt.received_at >= start, Receipt.received_at < end)
    if not include_voided:
        stmt = stmt.where(Receipt.voided_at.is_(None))

    receipts = (await session.scalars(stmt)).all()
    if not receipts:
        return []
    totals = await allocated_totals(session, owner_id, receipt_ids=[r.id for r in receipts])
    result = [_summary(r, totals[r.id]) for r in receipts]
    if unallocated:
        result = [r for r in result if r.unallocated_amount > 0]
    return result


@router.post("", response_model=ReceiptDetail, status_code=status.HTTP_201_CREATED)
async def create_receipt(
    payload: ReceiptCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """입금 기록. allocations 를 함께 보내면 같은 트랜잭션에서 배분까지 한다.

    배분 검사에 실패하면 입금 기록도 남지 않는다(요청 전체가 롤백된다).
    """
    receipt = Receipt(
        owner_id=owner_id,
        received_at=payload.received_at,
        amount=payload.amount,
        method=payload.method,
        payer_name=payload.payer_name,
        memo=payload.memo,
    )
    session.add(receipt)
    await session.flush()
    await _allocate(session, owner_id, receipt, payload.allocations)
    return await _detail(session, owner_id, receipt.id)


@router.get("/{receipt_id}", response_model=ReceiptDetail)
async def get_receipt(
    receipt_id: uuid.UUID, session: SessionDep, owner_id: CurrentUserId
) -> ReceiptDetail:
    return await _detail(session, owner_id, receipt_id)


@router.patch("/{receipt_id}", response_model=ReceiptDetail)
async def update_receipt(
    receipt_id: uuid.UUID,
    payload: ReceiptUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    receipt = await _lock_receipt(session, owner_id, receipt_id)
    changes = payload.model_dump(exclude_unset=True)
    for field in ("received_at", "method"):
        if field in changes and changes[field] is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{field} 는 비울 수 없습니다."
            )
    for field, value in changes.items():
        setattr(receipt, field, value)
    await session.flush()
    return await _detail(session, owner_id, receipt_id)


@router.post("/{receipt_id}/allocations", response_model=ReceiptDetail)
async def add_allocations(
    receipt_id: uuid.UUID,
    payload: list[AllocationIn],
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """기존 입금의 미배분 금액을 청구에 붙인다."""
    if not payload:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="배분할 항목이 없습니다.")
    receipt = await _lock_receipt(session, owner_id, receipt_id)
    await _allocate(session, owner_id, receipt, payload)
    return await _detail(session, owner_id, receipt_id)


@router.post("/{receipt_id}/void", response_model=ReceiptDetail)
async def void_receipt(
    receipt_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> ReceiptDetail:
    """잘못 기록한 입금을 무효화한다. 남아 있는 배분도 같은 사유로 함께 취소된다."""
    receipt = await _lock_receipt(session, owner_id, receipt_id)
    if receipt.voided_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="이미 무효화된 수납입니다.")

    now = _now()
    await session.execute(
        update(PaymentAllocation)
        .where(
            PaymentAllocation.owner_id == owner_id,
            PaymentAllocation.receipt_id == receipt.id,
            PaymentAllocation.reversed_at.is_(None),
        )
        .values(reversed_at=now, reversed_reason=f"수납 무효화: {payload.reason}")
        .execution_options(synchronize_session=False)
    )
    receipt.voided_at = now
    receipt.voided_reason = payload.reason
    await session.flush()
    return await _detail(session, owner_id, receipt_id)


@allocations_router.post("/{allocation_id}/reverse", response_model=AllocationRead)
async def reverse_allocation(
    allocation_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> PaymentAllocation:
    """배분 취소. 행은 남기고 reversed_at 만 채운다. 청구 잔액은 즉시 복구된다(§3.1.3)."""
    # 조건부 UPDATE 하나로 처리한다. 두 요청이 동시에 취소해도 한 번만 반영된다.
    allocation = (
        await session.scalars(
            update(PaymentAllocation)
            .where(
                PaymentAllocation.id == allocation_id,
                PaymentAllocation.owner_id == owner_id,
                PaymentAllocation.reversed_at.is_(None),
            )
            .values(reversed_at=_now(), reversed_reason=payload.reason)
            .returning(PaymentAllocation)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if allocation is not None:
        return allocation

    exists = await session.scalar(
        select(PaymentAllocation.id).where(
            PaymentAllocation.id == allocation_id, PaymentAllocation.owner_id == owner_id
        )
    )
    if exists is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="배분 기록을 찾을 수 없습니다.")
    raise HTTPException(status.HTTP_409_CONFLICT, detail="이미 취소된 배분입니다.")
