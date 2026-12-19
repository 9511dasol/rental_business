"""수납 기록과 배분. 기획서 §3.1.3, §5.5, §8.3.

수납(Receipt)은 실제로 들어온 돈 한 건, 배분(PaymentAllocation)은 그 돈을 어느 청구에
얼마 붙였는지다. 한 입금을 월세·관리비나 여러 달로 나눌 수 있고, 남는 돈은 미배분으로
둔다. 다음 달로 자동 이월하지 않는다.

이력 보존: 배분은 지우지 않고 reversed_at 으로 취소하며, 수납은 지우지 않고 voided_at 으로
무효화한다.

동시성: 배분을 추가할 때 수납과 대상 청구 행을 잠근 뒤 한도를 검사한다(services/locks.py).
두 요청이 같은 청구에 동시에 배분해 청구액을 넘기는 일을 막는다(§8.3).

앞부분은 DB 없이 도는 순수 규칙(테스트: tests/test_receipt_rules.py), 뒷부분은 DB 작업이다.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Charge, PaymentAllocation, Receipt
from app.schemas.billing import (
    AllocationIn,
    AllocationRead,
    ReceiptCreate,
    ReceiptDetail,
    ReceiptRead,
)
from app.services.billing_rules import month_bounds
from app.services.charges import allocated_totals
from app.services.errors import ConflictError, InvalidError, NotFoundError
from app.services.locks import CHARGE_NOT_FOUND, RECEIPT_NOT_FOUND, lock_charges, lock_receipt

# PATCH 에서 비울 수 없는 항목. memo·payer_name 은 비울 수 있다.
REQUIRED_ON_UPDATE = ("received_at", "method")


# ---------------------------------------------------------------------------
# 순수 규칙
# ---------------------------------------------------------------------------


def month_range(month: str, tz_name: str) -> tuple[datetime, datetime]:
    """'YYYY-MM' 의 [시작, 끝) 시각. 월 경계는 업무 시간대 자정으로 잡는다(§8.3)."""
    tz = ZoneInfo(tz_name)
    first, last = month_bounds(month)
    start = datetime.combine(first, time.min, tzinfo=tz)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz)
    return start, end


def to_receipt_read(receipt: Receipt, allocated: int) -> ReceiptRead:
    """수납 + 배분 합계·미배분 잔액. 무효화된 수납은 배분할 돈이 없다."""
    read = ReceiptRead.model_validate(receipt)
    read.allocated_amount = allocated
    read.unallocated_amount = 0 if receipt.voided_at else receipt.amount - allocated
    return read


def check_receipt_changes(changes: dict[str, Any]) -> None:
    """수정 내용에서 비울 수 없는 항목을 null 로 보냈는지 본다."""
    for field in REQUIRED_ON_UPDATE:
        if field in changes and changes[field] is None:
            raise InvalidError(f"{field} 는 비울 수 없습니다.")


def check_no_duplicate_charges(requested: Sequence[AllocationIn]) -> None:
    charge_ids = [item.charge_id for item in requested]
    if len(set(charge_ids)) != len(charge_ids):
        raise InvalidError("같은 청구가 두 번 들어 있습니다. 한 줄로 합쳐 주세요.")


def check_receipt_room(requested: Sequence[AllocationIn], receipt_left: int) -> None:
    """배분하려는 합계가 수납의 미배분 잔액 안에 있는지 본다."""
    total = sum(item.amount for item in requested)
    if total > receipt_left:
        raise ConflictError(
            f"배분하려는 금액 {total:,}원이 이 수납의 미배분 잔액 {receipt_left:,}원보다 큽니다."
        )


def check_charge_room(
    requested: Sequence[AllocationIn], charges: dict[uuid.UUID, Charge], used: dict[uuid.UUID, int]
) -> None:
    """각 청구에 배분하려는 금액이 청구 잔액 안에 있는지 본다."""
    for item in requested:
        charge = charges[item.charge_id]
        charge_left = charge.amount - used[charge.id]
        if item.amount > charge_left:
            raise ConflictError(
                f"{charge.billing_month} 청구의 잔액은 {charge_left:,}원입니다. "
                f"{item.amount:,}원을 배분할 수 없습니다. 남는 금액은 미배분으로 두세요."
            )


# ---------------------------------------------------------------------------
# 조회
# ---------------------------------------------------------------------------


async def list_receipts(
    session: AsyncSession,
    owner_id: uuid.UUID,
    *,
    month: str | None,
    unallocated: bool,
    include_voided: bool,
    tz_name: str,
) -> list[ReceiptRead]:
    """수납 목록. 최근 입금 순."""
    stmt = (
        select(Receipt)
        .where(Receipt.owner_id == owner_id)
        .order_by(Receipt.received_at.desc(), Receipt.id.desc())
    )
    if month is not None:
        start, end = month_range(month, tz_name)
        stmt = stmt.where(Receipt.received_at >= start, Receipt.received_at < end)
    if not include_voided:
        stmt = stmt.where(Receipt.voided_at.is_(None))

    receipts = (await session.scalars(stmt)).all()
    if not receipts:
        return []
    totals = await allocated_totals(session, owner_id, receipt_ids=[r.id for r in receipts])
    result = [to_receipt_read(r, totals[r.id]) for r in receipts]
    if unallocated:
        result = [r for r in result if r.unallocated_amount > 0]
    return result


async def receipt_detail(
    session: AsyncSession, owner_id: uuid.UUID, receipt_id: uuid.UUID
) -> ReceiptDetail:
    """수납 한 건과 배분 이력(취소된 배분 포함)."""
    receipt = (
        await session.scalars(
            select(Receipt).where(Receipt.id == receipt_id, Receipt.owner_id == owner_id)
        )
    ).one_or_none()
    if receipt is None:
        raise NotFoundError(RECEIPT_NOT_FOUND)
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
        **to_receipt_read(receipt, allocated).model_dump(),
        allocations=[AllocationRead.model_validate(a) for a in allocations],
    )


# ---------------------------------------------------------------------------
# 배분
# ---------------------------------------------------------------------------


async def allocate(
    session: AsyncSession,
    owner_id: uuid.UUID,
    receipt: Receipt,
    requested: Sequence[AllocationIn],
) -> None:
    """배분을 추가한다. receipt 는 이미 잠겨 있어야 한다(lock_receipt).

    전부 통과하거나 전부 거부한다. 일부만 들어가면 사용자가 무엇이 반영됐는지 알 수 없다.
    """
    if not requested:
        return
    if receipt.voided_at is not None:
        raise ConflictError("무효화된 수납에는 배분할 수 없습니다.")
    check_no_duplicate_charges(requested)

    charge_ids = [item.charge_id for item in requested]
    charges = await lock_charges(session, owner_id, charge_ids)
    # 남의 청구는 '없는 청구'와 구분하지 않는다. 존재 여부가 새어나가지 않게 한다.
    if any(cid not in charges for cid in charge_ids):
        raise NotFoundError(CHARGE_NOT_FOUND)
    if any(c.canceled_at is not None for c in charges.values()):
        raise ConflictError("취소된 청구에는 배분할 수 없습니다.")

    receipt_used = (await allocated_totals(session, owner_id, receipt_ids=[receipt.id]))[receipt.id]
    check_receipt_room(requested, receipt.amount - receipt_used)
    check_charge_room(
        requested, charges, await allocated_totals(session, owner_id, charge_ids=charge_ids)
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


# ---------------------------------------------------------------------------
# 수납 기록·수정·무효화
# ---------------------------------------------------------------------------


async def create_receipt(
    session: AsyncSession, owner_id: uuid.UUID, payload: ReceiptCreate
) -> uuid.UUID:
    """입금을 기록하고, 배분이 함께 오면 같은 트랜잭션에서 배분한다. 수납 id 를 돌려준다.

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
    await allocate(session, owner_id, receipt, payload.allocations)
    return receipt.id


async def update_receipt(
    session: AsyncSession, owner_id: uuid.UUID, receipt_id: uuid.UUID, changes: dict[str, Any]
) -> None:
    """입금 시각·방법·입금자·메모를 고친다. 금액은 고치지 않는다(무효화 후 다시 기록)."""
    receipt = await lock_receipt(session, owner_id, receipt_id)
    check_receipt_changes(changes)
    for field, value in changes.items():
        setattr(receipt, field, value)
    await session.flush()


async def add_allocations(
    session: AsyncSession,
    owner_id: uuid.UUID,
    receipt_id: uuid.UUID,
    requested: Sequence[AllocationIn],
) -> None:
    """기존 입금의 미배분 금액을 청구에 붙인다."""
    if not requested:
        raise InvalidError("배분할 항목이 없습니다.")
    receipt = await lock_receipt(session, owner_id, receipt_id)
    await allocate(session, owner_id, receipt, requested)


async def void_receipt(
    session: AsyncSession, owner_id: uuid.UUID, receipt_id: uuid.UUID, reason: str
) -> None:
    """잘못 기록한 입금을 무효화한다. 남아 있는 배분도 같은 사유로 함께 취소된다."""
    receipt = await lock_receipt(session, owner_id, receipt_id)
    if receipt.voided_at is not None:
        raise ConflictError("이미 무효화된 수납입니다.")

    now = datetime.now(UTC)
    await session.execute(
        update(PaymentAllocation)
        .where(
            PaymentAllocation.owner_id == owner_id,
            PaymentAllocation.receipt_id == receipt.id,
            PaymentAllocation.reversed_at.is_(None),
        )
        .values(reversed_at=now, reversed_reason=f"수납 무효화: {reason}")
        .execution_options(synchronize_session=False)
    )
    receipt.voided_at = now
    receipt.voided_reason = reason
    await session.flush()


async def reverse_allocation(
    session: AsyncSession, owner_id: uuid.UUID, allocation_id: uuid.UUID, reason: str
) -> PaymentAllocation:
    """배분 취소. 행은 남기고 reversed_at 만 채운다. 청구 잔액은 즉시 복구된다(§3.1.3).

    조건부 UPDATE 하나로 처리한다. 두 요청이 동시에 취소해도 한 번만 반영된다.
    """
    allocation = (
        await session.scalars(
            update(PaymentAllocation)
            .where(
                PaymentAllocation.id == allocation_id,
                PaymentAllocation.owner_id == owner_id,
                PaymentAllocation.reversed_at.is_(None),
            )
            .values(reversed_at=datetime.now(UTC), reversed_reason=reason)
            .returning(PaymentAllocation)
            .execution_options(populate_existing=True)
        )
    ).one_or_none()
    if allocation is not None:
        return allocation

    found = await session.scalar(
        select(PaymentAllocation.id).where(
            PaymentAllocation.id == allocation_id, PaymentAllocation.owner_id == owner_id
        )
    )
    if found is None:
        raise NotFoundError("배분 기록을 찾을 수 없습니다.")
    raise ConflictError("이미 취소된 배분입니다.")
