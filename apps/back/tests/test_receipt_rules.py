"""청구·수납 규칙(services/charges.py, services/receipts.py 의 순수 함수). DB 없이 돈다.

기획서 §3.1.1(청구 수정·취소), §3.1.3(배분 한도), §8.3(월 경계).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.models import Charge, Receipt
from app.schemas.billing import AllocationIn
from app.services.billing_rules import ChargeState
from app.services.charges import check_new_amount, check_no_allocation, filter_by_derived
from app.services.errors import ConflictError, InvalidError
from app.services.receipts import (
    check_charge_room,
    check_no_duplicate_charges,
    check_receipt_changes,
    check_receipt_room,
    month_range,
    to_receipt_read,
)

SEOUL = ZoneInfo("Asia/Seoul")


# --- 청구 수정·취소 -------------------------------------------------------------------------


def test_amount_cannot_go_below_allocated() -> None:
    check_new_amount(300_000, 300_000)
    with pytest.raises(ConflictError, match="300,000원"):
        check_new_amount(299_999, 300_000)


def test_charge_with_allocation_cannot_be_canceled() -> None:
    check_no_allocation(0)
    with pytest.raises(ConflictError, match="1원"):
        check_no_allocation(1)


def test_filter_by_derived_state_and_overdue() -> None:
    class Row:
        def __init__(self, state, overdue):
            self.state, self.overdue = state, overdue

    rows = [
        Row(ChargeState.PAID, False),
        Row(ChargeState.PARTIAL, True),
        Row(ChargeState.PARTIAL, False),
    ]
    assert filter_by_derived(rows, state=None, overdue=None) == rows
    assert filter_by_derived(rows, state=ChargeState.PARTIAL, overdue=None) == rows[1:]
    assert filter_by_derived(rows, state=ChargeState.PARTIAL, overdue=True) == [rows[1]]


# --- 배분 한도 ------------------------------------------------------------------------------


def _alloc(charge_id: uuid.UUID, amount: int) -> AllocationIn:
    return AllocationIn(charge_id=charge_id, amount=amount)


def test_same_charge_twice_is_rejected() -> None:
    cid = uuid.uuid4()
    check_no_duplicate_charges([_alloc(cid, 1), _alloc(uuid.uuid4(), 1)])
    with pytest.raises(InvalidError, match="두 번"):
        check_no_duplicate_charges([_alloc(cid, 1), _alloc(cid, 1)])


def test_receipt_room() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    check_receipt_room([_alloc(a, 300_000), _alloc(b, 60_000)], 360_000)
    with pytest.raises(ConflictError, match="360,001원"):
        check_receipt_room([_alloc(a, 300_001), _alloc(b, 60_000)], 360_000)


def test_charge_room_uses_amount_minus_allocated() -> None:
    cid = uuid.uuid4()
    charges = {cid: Charge(id=cid, amount=600_000, billing_month="2026-12")}
    check_charge_room([_alloc(cid, 300_000)], charges, {cid: 300_000})
    with pytest.raises(ConflictError, match="2026-12 청구의 잔액은 300,000원"):
        check_charge_room([_alloc(cid, 300_001)], charges, {cid: 300_000})


# --- 수납 표시·수정 -------------------------------------------------------------------------


def _receipt(**overrides) -> Receipt:
    fields = {
        "id": uuid.uuid4(),
        "received_at": datetime(2026, 12, 10, 9, 0, tzinfo=SEOUL),
        "amount": 400_000,
        "method": "BANK_TRANSFER",
        "payer_name": None,
        "memo": None,
        "voided_at": None,
        "voided_reason": None,
        "created_at": datetime(2026, 12, 10, tzinfo=SEOUL),
        "updated_at": datetime(2026, 12, 10, tzinfo=SEOUL),
    }
    fields.update(overrides)
    return Receipt(**fields)


def test_receipt_read_unallocated() -> None:
    read = to_receipt_read(_receipt(), 360_000)
    assert (read.allocated_amount, read.unallocated_amount) == (360_000, 40_000)
    voided = to_receipt_read(_receipt(voided_at=datetime(2026, 12, 11, tzinfo=SEOUL)), 0)
    assert voided.unallocated_amount == 0


def test_required_receipt_fields_cannot_be_nulled() -> None:
    check_receipt_changes({"memo": None, "payer_name": None})
    with pytest.raises(InvalidError, match="received_at"):
        check_receipt_changes({"received_at": None})
    with pytest.raises(InvalidError, match="method"):
        check_receipt_changes({"method": None})


def test_month_range_uses_business_midnight() -> None:
    start, end = month_range("2026-12", "Asia/Seoul")
    assert start == datetime(2026, 12, 1, tzinfo=SEOUL)
    assert end == datetime(2027, 1, 1, tzinfo=SEOUL)
    assert start.date() == date(2026, 12, 1)
