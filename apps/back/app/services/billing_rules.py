"""기획서 §3.1 금액 규칙. DB를 모르는 순수 함수만 둔다.

금액 규칙이 존재하는 유일한 곳이다(결정 D-016). 프론트엔드의 lib/mock/billing.ts 는
화면 시연용 사본이며 §9 6번 단계에서 지운다. 규칙을 바꿀 때는 기획서 §3.1 과 이 파일을
함께 고치고 tests/test_billing_rules.py 를 맞춘다.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.models.enums import ChargeType

MONTH_PATTERN = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")


# ---------------------------------------------------------------------------
# 월 ('YYYY-MM') 다루기
# ---------------------------------------------------------------------------


def parse_month(month: str) -> tuple[int, int]:
    if not MONTH_PATTERN.match(month):
        raise ValueError(f"청구 월은 'YYYY-MM' 형식이어야 합니다: {month!r}")
    year, mon = month.split("-")
    return int(year), int(mon)


def month_of(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def days_in_month(month: str) -> int:
    year, mon = parse_month(month)
    return calendar.monthrange(year, mon)[1]


def month_bounds(month: str) -> tuple[date, date]:
    """그 달의 1일과 말일."""
    year, mon = parse_month(month)
    return date(year, mon, 1), date(year, mon, days_in_month(month))


def next_month(month: str) -> str:
    year, mon = parse_month(month)
    return f"{year + 1:04d}-01" if mon == 12 else f"{year:04d}-{mon + 1:02d}"


def months_between(first: str, last: str) -> list[str]:
    """first 부터 last 까지(양끝 포함). first > last 이면 빈 목록."""
    months: list[str] = []
    current = first
    while current <= last:
        months.append(current)
        current = next_month(current)
    return months


def today_in(tz_name: str) -> date:
    """업무 날짜의 '오늘'. 서버 시간대가 아니라 설정의 시간대(Asia/Seoul) 기준이다(§8.3)."""
    return datetime.now(ZoneInfo(tz_name)).date()


# ---------------------------------------------------------------------------
# 청구 생성 (§3.1.1 ~ §3.1.2)
# ---------------------------------------------------------------------------


def due_date(month: str, payment_day: int) -> date:
    """납기일. 그 달에 없는 날짜면 말일로 보정한다. 31일 + 2월 -> 2월 28일(윤년 29일)."""
    year, mon = parse_month(month)
    return date(year, mon, min(payment_day, days_in_month(month)))


def prorate(monthly_amount: int, days: int, total_days: int) -> int:
    """일할 계산. 원 단위 절사. 정수 연산만 쓴다(부동소수점 금지, §8.3)."""
    return monthly_amount * days // total_days


@dataclass(frozen=True)
class PlannedCharge:
    billing_month: str
    type: ChargeType
    amount: int
    due_date: date
    is_prorated: bool


def plan_charges(
    *,
    month: str,
    start_date: date,
    end_date: date,
    payment_day: int,
    monthly_rent: int,
    maintenance_fee: int,
) -> list[PlannedCharge]:
    """한 계약의 한 달 치 청구. 월세와 관리비를 각각 1건으로 만들고 합산하지 않는다.

    계약 상태(ACTIVE 여부)는 호출하는 쪽이 거른다. 여기서는 기간과 금액만 본다.

    금액이 0원인 청구는 만들지 않는다. 관리비가 없는 계약, 월세가 없는 전세 계약,
    일할 결과가 0원으로 절사된 경우다. 0원 청구는 생성 즉시 '완료'로 보여 화면만 어지럽힌다.
    """
    first, last = month_bounds(month)
    occupied_from = max(start_date, first)
    occupied_to = min(end_date, last)
    if occupied_from > occupied_to:
        return []

    total = days_in_month(month)
    # 시작일과 종료일을 모두 포함한다(§3.1.2).
    days = (occupied_to - occupied_from).days + 1
    is_prorated = days < total
    due = due_date(month, payment_day)

    planned: list[PlannedCharge] = []
    for charge_type, monthly in (
        (ChargeType.RENT, monthly_rent),
        (ChargeType.MAINTENANCE, maintenance_fee),
    ):
        amount = prorate(monthly, days, total) if is_prorated else monthly
        if amount > 0:
            planned.append(PlannedCharge(month, charge_type, amount, due, is_prorated))
    return planned


# ---------------------------------------------------------------------------
# 청구 상태 (§3.1.3, 결정 D-019 — 저장하지 않고 산출한다)
# ---------------------------------------------------------------------------


class ChargeState(StrEnum):
    SCHEDULED = "SCHEDULED"  # 배분 0
    PARTIAL = "PARTIAL"  # 0 < 배분 < 청구액
    PAID = "PAID"  # 배분 = 청구액
    CANCELED = "CANCELED"


@dataclass(frozen=True)
class ChargeStatus:
    allocated: int
    balance: int
    state: ChargeState
    # 납기 익일부터 True. 금액 집계용이며 알림 유예 3일과는 별개다(§3.1.3).
    overdue: bool


def charge_status(
    *,
    amount: int,
    allocated: int,
    due: date,
    canceled: bool,
    today: date,
) -> ChargeStatus:
    """allocated 는 취소되지 않은 배분(reversed_at 없음)의 합계여야 한다."""
    balance = max(amount - allocated, 0)
    if canceled:
        return ChargeStatus(allocated, balance, ChargeState.CANCELED, overdue=False)
    if balance == 0:
        return ChargeStatus(allocated, 0, ChargeState.PAID, overdue=False)
    overdue = today > due
    state = ChargeState.PARTIAL if allocated > 0 else ChargeState.SCHEDULED
    return ChargeStatus(allocated, balance, state, overdue)
