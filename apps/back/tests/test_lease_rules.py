"""계약 규칙(services/leases.py 의 순수 함수). DB 없이 돈다. 기획서 §3.1.5, §3.1.6."""

from __future__ import annotations

from datetime import date

import pytest

from app.models import Lease
from app.models.enums import BuildingType, LeaseStatus, LeaseType, VatMode
from app.services.errors import InvalidError
from app.services.leases import (
    check_merged_terms,
    check_vat_choice_on_update,
    expiry_status,
    resolve_vat_modes,
)

COMMERCIAL = BuildingType.COMMERCIAL
VILLA = BuildingType.VILLA


def _values(**overrides):
    values = {
        "lease_type": LeaseType.MONTHLY,
        "monthly_rent": 1_000_000,
        "maintenance_fee": 100_000,
        "rent_vat_mode": None,
        "maintenance_vat_mode": None,
    }
    values.update(overrides)
    return values


# --- 등록할 때 부가세 설정 ---------------------------------------------------------------


def test_non_commercial_defaults_to_none() -> None:
    assert resolve_vat_modes(_values(), VILLA) == {
        "rent_vat_mode": VatMode.NONE,
        "maintenance_vat_mode": VatMode.NONE,
    }


def test_commercial_requires_choice_for_each_billed_item() -> None:
    with pytest.raises(InvalidError, match="월세"):
        resolve_vat_modes(_values(), COMMERCIAL)
    with pytest.raises(InvalidError, match="관리비"):
        resolve_vat_modes(_values(rent_vat_mode=VatMode.EXCLUSIVE), COMMERCIAL)


def test_commercial_zero_items_and_jeonse_rent_need_no_choice() -> None:
    modes = resolve_vat_modes(
        _values(
            lease_type=LeaseType.JEONSE, monthly_rent=0, maintenance_vat_mode=VatMode.INCLUSIVE
        ),
        COMMERCIAL,
    )
    assert modes == {"rent_vat_mode": VatMode.NONE, "maintenance_vat_mode": VatMode.INCLUSIVE}


def test_explicit_choice_is_kept() -> None:
    modes = resolve_vat_modes(_values(rent_vat_mode=VatMode.EXCLUSIVE), VILLA)
    assert modes["rent_vat_mode"] is VatMode.EXCLUSIVE


# --- 수정할 때 부가세 설정 ---------------------------------------------------------------


def test_commercial_update_filling_zero_item_needs_choice() -> None:
    current = {"monthly_rent": 1_000_000, "maintenance_fee": 0}
    with pytest.raises(InvalidError, match="관리비"):
        check_vat_choice_on_update(current, {"maintenance_fee": 50_000}, COMMERCIAL)
    check_vat_choice_on_update(
        current, {"maintenance_fee": 50_000, "maintenance_vat_mode": VatMode.NONE}, COMMERCIAL
    )


def test_update_changing_existing_amount_or_non_commercial_is_free() -> None:
    current = {"monthly_rent": 1_000_000, "maintenance_fee": 0}
    check_vat_choice_on_update(current, {"monthly_rent": 1_200_000}, COMMERCIAL)
    check_vat_choice_on_update(current, {"maintenance_fee": 50_000}, VILLA)


# --- 합친 계약 검사 -----------------------------------------------------------------------


def _lease(**overrides) -> Lease:
    fields = {
        "lease_type": LeaseType.JEONSE,
        "deposit": 150_000_000,
        "monthly_rent": 0,
        "start_date": date(2026, 1, 1),
        "end_date": date(2027, 12, 31),
    }
    fields.update(overrides)
    return Lease(**fields)


def test_merged_terms() -> None:
    check_merged_terms(_lease())
    with pytest.raises(InvalidError, match="종료일"):
        check_merged_terms(_lease(end_date=date(2025, 12, 31)))
    with pytest.raises(InvalidError, match="전세"):
        check_merged_terms(_lease(monthly_rent=10))
    with pytest.raises(InvalidError, match="전세"):
        check_merged_terms(_lease(deposit=0))
    check_merged_terms(_lease(lease_type=LeaseType.MONTHLY, monthly_rent=500_000))


# --- 만기 목록 -----------------------------------------------------------------------------

TODAY = date(2026, 12, 20)


@pytest.mark.parametrize(
    ("status", "end", "held", "listed", "outstanding", "days_left"),
    [
        (LeaseStatus.ACTIVE, date(2027, 2, 18), 0, True, False, 60),  # 90일 안
        (LeaseStatus.ACTIVE, date(2027, 3, 21), 0, False, False, 91),  # 91일, 90일 밖
        (LeaseStatus.ACTIVE, date(2026, 12, 1), 0, True, False, -19),  # 지났고 돌려줌
        (LeaseStatus.ACTIVE, date(2026, 12, 1), 10, True, True, -19),  # 지났고 남음
        (LeaseStatus.ENDED, date(2028, 1, 1), 10, True, True, 377),  # 중도 종료, 남음
        (LeaseStatus.ENDED, date(2026, 12, 1), 0, False, False, -19),  # 끝났고 정리됨
        (LeaseStatus.CANCELLED, date(2027, 1, 1), 0, False, False, 12),  # 취소, 남은 것 없음
    ],
)
def test_expiry_status(status, end, held, listed, outstanding, days_left) -> None:
    result = expiry_status(status, end, held, today=TODAY, within_days=90)
    assert (result.listed, result.outstanding) == (listed, outstanding)
    if listed:
        assert result.days_left == days_left
