"""기획서 §3.1.5(상가 부가세)와 §3.1.6(전세) 금액 규칙. DB 없이 돈다.

기획서 본문의 예시(§3.1.5 일할 예, §9.6 시나리오 12·13·14)를 그대로 옮겼다.
기획서 예시를 고치면 여기도 같이 고친다.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.models.enums import (
    DEPOSIT_KIND_DIRECTION,
    ChargeType,
    DepositDirection,
    DepositEntryKind,
    LeaseType,
    VatMode,
)
from app.schemas.deposit import DepositEntryCreate
from app.schemas.lease import LeaseCreate
from app.schemas.tenant import TenantCreate, is_valid_business_reg_no
from app.services.billing_rules import charge_amount, plan_charges, resplit_vat, split_inclusive

# 검증번호가 맞는 가상의 번호. 실재 사업자인지는 알 수 없고 알 필요도 없다.
VALID_BRN = "1234567891"


def _plan(month: str, **overrides):
    lease = {
        "start_date": date(2026, 3, 15),
        "end_date": date(2027, 3, 14),
        "payment_day": 10,
        "monthly_rent": 1_000_000,
        "maintenance_fee": 0,
    }
    lease.update(overrides)
    return plan_charges(month=month, **lease)


# --- 부가세 -----------------------------------------------------------------------------


def test_exclusive_adds_ten_percent() -> None:
    """§9.6 시나리오 12: 별도 1,000,000원 → 청구 1,100,000원, 부가세 100,000원."""
    [rent] = _plan("2026-04", rent_vat_mode=VatMode.EXCLUSIVE)
    assert (rent.amount, rent.vat_amount, rent.vat_mode) == (1_100_000, 100_000, VatMode.EXCLUSIVE)


def test_inclusive_keeps_total_and_splits() -> None:
    """§9.6 시나리오 13: 포함 1,100,000원 → 청구 1,100,000원, 공급가 1,000,000원."""
    [rent] = _plan("2026-04", monthly_rent=1_100_000, rent_vat_mode=VatMode.INCLUSIVE)
    assert (rent.amount, rent.vat_amount) == (1_100_000, 100_000)


def test_none_has_no_vat() -> None:
    [rent] = _plan("2026-04")
    assert (rent.amount, rent.vat_amount, rent.vat_mode) == (1_000_000, 0, VatMode.NONE)


def test_exclusive_prorates_supply_first() -> None:
    """§3.1.5 예: 3월 15일 시작이면 공급가 548,387원, 부가세 54,838원, 청구 603,225원."""
    [rent] = _plan("2026-03", rent_vat_mode=VatMode.EXCLUSIVE)
    assert rent.is_prorated
    assert (rent.amount, rent.vat_amount) == (603_225, 54_838)
    assert rent.amount - rent.vat_amount == 548_387


def test_inclusive_prorates_total_first() -> None:
    [rent] = _plan("2026-03", monthly_rent=1_100_000, rent_vat_mode=VatMode.INCLUSIVE)
    # 1,100,000 × 17 ÷ 31 = 603,225 → 공급가 603,225 × 10 ÷ 11 = 548,386, 부가세 54,839
    assert (rent.amount, rent.vat_amount) == (603_225, 54_839)


def test_rent_and_maintenance_vat_are_independent() -> None:
    charges = _plan(
        "2026-04",
        maintenance_fee=100_000,
        rent_vat_mode=VatMode.EXCLUSIVE,
        maintenance_vat_mode=VatMode.NONE,
    )
    assert [(c.type, c.amount, c.vat_amount) for c in charges] == [
        (ChargeType.RENT, 1_100_000, 100_000),
        (ChargeType.MAINTENANCE, 100_000, 0),
    ]


@pytest.mark.parametrize("total", [0, 1, 10, 11, 999, 1_000_001, 603_225, 1_234_567_891])
def test_inclusive_split_always_adds_up(total: int) -> None:
    split = split_inclusive(total)
    assert split.supply + split.vat == total
    assert 0 <= split.vat <= total


@pytest.mark.parametrize(
    ("monthly", "days", "total_days"),
    [(1_000_000, 17, 31), (1_000_000, 31, 31), (333_333, 1, 30), (7, 3, 28), (550_000, 29, 31)],
)
def test_resplit_reproduces_exclusive_charge(monthly: int, days: int, total_days: int) -> None:
    """별도로 만든 청구의 금액을 그대로 다시 넣으면 처음과 같은 부가세가 나와야 한다."""
    made = charge_amount(monthly, VatMode.EXCLUSIVE, days=days, total_days=total_days)
    assert resplit_vat(made.total, VatMode.EXCLUSIVE) == made


def test_resplit_on_edit() -> None:
    # 별도 청구를 550,000원으로 고치면 공급가 500,000원 + 부가세 50,000원
    assert resplit_vat(550_000, VatMode.EXCLUSIVE).vat == 50_000
    # 그렇게 만들 수 없는 금액은 포함가 역산으로 나눈다. 합은 항상 맞는다.
    odd = resplit_vat(10, VatMode.EXCLUSIVE)
    assert odd.supply + odd.vat == 10
    assert resplit_vat(550_000, VatMode.NONE).vat == 0
    assert resplit_vat(1_100_000, VatMode.INCLUSIVE).vat == 100_000


# --- 전세 -------------------------------------------------------------------------------


def test_jeonse_has_no_rent_charge() -> None:
    """§9.6 시나리오 14: 전세는 월세 청구 없이 관리비만."""
    charges = _plan("2026-04", lease_type=LeaseType.JEONSE, monthly_rent=0, maintenance_fee=50_000)
    assert [(c.type, c.amount) for c in charges] == [(ChargeType.MAINTENANCE, 50_000)]


def test_jeonse_ignores_rent_even_if_passed() -> None:
    """0원 규칙에 기대지 않고 유형으로 건너뛴다."""
    charges = _plan("2026-04", lease_type=LeaseType.JEONSE, monthly_rent=999, maintenance_fee=0)
    assert charges == []


def _lease_payload(**overrides):
    payload = {
        "unit_id": "00000000-0000-0000-0000-000000000001",
        "tenant_id": "00000000-0000-0000-0000-000000000002",
        "deposit": 150_000_000,
        "monthly_rent": 0,
        "maintenance_fee": 50_000,
        "start_date": "2026-01-01",
        "end_date": "2027-12-31",
        "payment_day": 25,
        "lease_type": "JEONSE",
    }
    payload.update(overrides)
    return payload


def test_jeonse_lease_terms_are_validated() -> None:
    LeaseCreate.model_validate(_lease_payload())
    with pytest.raises(ValueError, match="전세"):
        LeaseCreate.model_validate(_lease_payload(monthly_rent=100_000))
    with pytest.raises(ValueError, match="전세"):
        LeaseCreate.model_validate(_lease_payload(deposit=0))
    # 반전세는 월세 유형이다. 보증금이 크고 월세가 있어도 된다.
    LeaseCreate.model_validate(_lease_payload(lease_type="MONTHLY", monthly_rent=200_000))


# --- 보증금 기록 -------------------------------------------------------------------------


def test_every_kind_has_a_direction_rule() -> None:
    assert set(DEPOSIT_KIND_DIRECTION) == set(DepositEntryKind)


def test_deposit_entry_direction_is_derived() -> None:
    entry = DepositEntryCreate(kind="BALANCE", amount=135_000_000, occurred_on=date(2026, 1, 1))
    assert entry.direction is DepositDirection.IN
    entry = DepositEntryCreate(kind="FINAL_REFUND", amount=1, due_date=date(2027, 12, 31))
    assert entry.direction is DepositDirection.OUT


def test_deposit_entry_rejects_wrong_or_missing_fields() -> None:
    with pytest.raises(ValueError, match="방향"):
        DepositEntryCreate(kind="BALANCE", amount=1, direction="OUT", occurred_on=date(2026, 1, 1))
    with pytest.raises(ValueError, match="direction"):
        DepositEntryCreate(kind="OTHER", amount=1, occurred_on=date(2026, 1, 1))
    with pytest.raises(ValueError, match="날짜"):
        DepositEntryCreate(kind="BALANCE", amount=1)
    with pytest.raises(ValueError, match="자동"):
        DepositEntryCreate(kind="TRANSFER_IN", amount=1, occurred_on=date(2026, 1, 1))
    with pytest.raises(ValueError):
        DepositEntryCreate(kind="BALANCE", amount=0, occurred_on=date(2026, 1, 1))


# --- 임차인 사업자 정보 --------------------------------------------------------------------


def test_business_reg_no_checksum() -> None:
    assert is_valid_business_reg_no(VALID_BRN)
    assert not is_valid_business_reg_no("1234567890")
    assert not is_valid_business_reg_no("123456789")
    assert not is_valid_business_reg_no("12345678ab")


def test_business_reg_no_is_normalized() -> None:
    tenant = TenantCreate(name="가상상사", business_reg_no="123-45-67891")
    assert tenant.business_reg_no == VALID_BRN
    assert TenantCreate(name="개인", business_reg_no="").business_reg_no is None
    with pytest.raises(ValueError, match="사업자등록번호"):
        TenantCreate(name="가상상사", business_reg_no="123-45-67890")
