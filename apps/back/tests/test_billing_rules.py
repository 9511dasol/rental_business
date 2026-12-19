"""기획서 §3.1 금액 규칙 검증. DB 없이 돈다.

기획서 본문의 예시(§3.1.2 표, §3.1.3 표)를 그대로 옮겨 두었다. 기획서 예시를 고치면
여기도 같이 고친다.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.models.enums import ChargeType
from app.services.billing_rules import (
    ChargeState,
    charge_status,
    days_in_month,
    due_date,
    month_bounds,
    months_between,
    parse_month,
    plan_charges,
)


def _plan(month: str, **overrides):
    lease = {
        "start_date": date(2026, 3, 15),
        "end_date": date(2026, 8, 10),
        "payment_day": 10,
        "monthly_rent": 600_000,
        "maintenance_fee": 0,
    }
    lease.update(overrides)
    return plan_charges(month=month, **lease)


# --- §3.1.2 기획서 예시: 월세 600,000원, 3월 15일 시작 / 8월 10일 종료 -------------------


@pytest.mark.parametrize(
    ("month", "amount", "prorated"),
    [
        ("2026-03", 329_032, True),  # 17일 / 31일
        ("2026-04", 600_000, False),
        ("2026-07", 600_000, False),
        ("2026-08", 193_548, True),  # 10일 / 31일
    ],
)
def test_plan_example_from_spec(month: str, amount: int, prorated: bool) -> None:
    [rent] = _plan(month)
    assert rent.type is ChargeType.RENT
    assert rent.amount == amount
    assert rent.is_prorated is prorated


def test_no_charge_outside_lease_period() -> None:
    assert _plan("2026-02") == []
    assert _plan("2026-09") == []


def test_rent_and_maintenance_are_separate_charges() -> None:
    charges = _plan("2026-04", maintenance_fee=50_000)
    assert [(c.type, c.amount) for c in charges] == [
        (ChargeType.RENT, 600_000),
        (ChargeType.MAINTENANCE, 50_000),
    ]


def test_maintenance_is_prorated_with_same_rule() -> None:
    charges = _plan("2026-03", maintenance_fee=50_000)
    # 50,000 × 17 ÷ 31 = 27,419.35… → 절사
    assert [c.amount for c in charges] == [329_032, 27_419]
    assert all(c.is_prorated for c in charges)


def test_zero_amount_charges_are_skipped() -> None:
    assert _plan("2026-04", monthly_rent=0) == []
    # 일할 결과가 0원으로 절사되는 경우: 10원 × 1일 ÷ 31일
    assert _plan("2026-08", monthly_rent=10, end_date=date(2026, 8, 1)) == []


def test_single_day_lease_counts_both_ends() -> None:
    [rent] = _plan("2026-04", start_date=date(2026, 4, 30), end_date=date(2026, 4, 30))
    assert rent.amount == 600_000 * 1 // 30


def test_full_month_lease_is_not_prorated() -> None:
    [rent] = _plan("2026-04", start_date=date(2026, 4, 1), end_date=date(2026, 4, 30))
    assert rent.amount == 600_000
    assert rent.is_prorated is False


# --- 납기일 말일 보정 ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("month", "payment_day", "expected"),
    [
        ("2026-02", 31, date(2026, 2, 28)),
        ("2028-02", 31, date(2028, 2, 29)),  # 윤년
        ("2026-04", 31, date(2026, 4, 30)),
        ("2026-01", 31, date(2026, 1, 31)),
        ("2026-02", 10, date(2026, 2, 10)),
    ],
)
def test_due_date_clamps_to_month_end(month: str, payment_day: int, expected: date) -> None:
    assert due_date(month, payment_day) == expected


def test_charge_due_date_uses_payment_day_even_when_prorated() -> None:
    [rent] = _plan("2026-03", payment_day=5)
    # 3월 15일 입주라도 납기는 그 달의 납부일이다(선불, §3.1).
    assert rent.due_date == date(2026, 3, 5)


# --- 월 계산 --------------------------------------------------------------------------


def test_month_helpers() -> None:
    assert days_in_month("2026-02") == 28
    assert month_bounds("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
    assert months_between("2026-11", "2027-02") == ["2026-11", "2026-12", "2027-01", "2027-02"]
    assert months_between("2026-03", "2026-02") == []


@pytest.mark.parametrize("bad", ["2026-13", "2026-1", "26-01", "2026/01", ""])
def test_parse_month_rejects_bad_format(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_month(bad)


# --- §3.1.3 상태 표 ------------------------------------------------------------------

DUE = date(2026, 12, 10)
BEFORE = date(2026, 12, 10)  # 납기 당일은 아직 연체가 아니다
AFTER = date(2026, 12, 11)  # 납기 익일부터 연체


@pytest.mark.parametrize(
    ("allocated", "today", "state", "overdue", "balance"),
    [
        (0, BEFORE, ChargeState.SCHEDULED, False, 600_000),
        (0, AFTER, ChargeState.SCHEDULED, True, 600_000),
        (300_000, BEFORE, ChargeState.PARTIAL, False, 300_000),
        (300_000, AFTER, ChargeState.PARTIAL, True, 300_000),
        (600_000, AFTER, ChargeState.PAID, False, 0),
    ],
)
def test_charge_status_table(
    allocated: int, today: date, state: ChargeState, overdue: bool, balance: int
) -> None:
    status = charge_status(
        amount=600_000, allocated=allocated, due=DUE, canceled=False, today=today
    )
    assert (status.state, status.overdue, status.balance) == (state, overdue, balance)


def test_partial_then_full_becomes_paid() -> None:
    """§9 검증 시나리오 3: 600,000원 청구에 300,000원을 두 번 배분하면 완료."""
    first = charge_status(amount=600_000, allocated=300_000, due=DUE, canceled=False, today=AFTER)
    second = charge_status(amount=600_000, allocated=600_000, due=DUE, canceled=False, today=AFTER)
    assert first.state is ChargeState.PARTIAL
    assert second.state is ChargeState.PAID


def test_canceled_charge_is_never_overdue() -> None:
    status = charge_status(amount=600_000, allocated=0, due=DUE, canceled=True, today=AFTER)
    assert status.state is ChargeState.CANCELED
    assert status.overdue is False
