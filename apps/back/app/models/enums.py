"""도메인 열거형.

Postgres 네이티브 enum 으로 만든다. 값 추가는 `ALTER TYPE ... ADD VALUE` 가 필요하고
값 삭제는 불가능하므로, 아직 확정되지 않은 축(기획서 §10)은 값을 넉넉히 잡기보다
확정된 값만 두고 나중에 마이그레이션으로 추가한다.
"""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum as SAEnum


def pg_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    """StrEnum 을 Postgres 네이티브 enum 타입으로 매핑한다.

    values_callable 을 주지 않으면 SQLAlchemy 가 멤버 '이름'을 저장한다.
    값과 이름이 같더라도 의도를 명시해 둔다.
    """
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=True,
        create_type=True,
        validate_strings=True,
        values_callable=lambda cls: [member.value for member in cls],
    )


class BuildingType(StrEnum):
    """기획서 §8.3 건물 유형. URL 의 /properties/[type] 값과 1:1 대응한다."""

    VILLA = "VILLA"
    OFFICETEL = "OFFICETEL"
    COMMERCIAL = "COMMERCIAL"
    APARTMENT = "APARTMENT"


class LeaseStatus(StrEnum):
    """계약 상태. '시작 예정'과 '중도 종료' 표현은 기획서 §10 미결."""

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    ENDED = "ENDED"
    CANCELLED = "CANCELLED"


class LeaseType(StrEnum):
    """계약 유형(기획서 §3.1.6, D-045).

    반전세(보증금이 크고 월세가 적은 계약)는 따로 두지 않고 MONTHLY 로 등록한다.
    JEONSE 는 월세가 0원이고 보증금이 0원보다 크다(DB CHECK).
    """

    MONTHLY = "MONTHLY"
    JEONSE = "JEONSE"


class VatMode(StrEnum):
    """월세·관리비의 부가세 설정(기획서 §3.1.5, D-044).

    NONE: 부가세 없음(주택, 부가세를 따로 받지 않는 임대인).
    EXCLUSIVE: 계약 금액이 공급가다. 청구액 = 공급가 + 부가세 10%.
    INCLUSIVE: 계약 금액이 부가세를 포함한 합계다. 청구액은 그대로이고 부가세를 역산한다.
    앱은 과세 대상인지 판정하지 않는다. 임대인이 고른다.
    """

    NONE = "NONE"
    EXCLUSIVE = "EXCLUSIVE"
    INCLUSIVE = "INCLUSIVE"


class DepositDirection(StrEnum):
    """보증금이 들어왔는지(IN) 나갔는지(OUT). 앱은 돈을 옮기지 않고 기록만 한다."""

    IN = "IN"
    OUT = "OUT"


class DepositEntryKind(StrEnum):
    """보증금 기록의 종류(기획서 §3.1.6)."""

    PRIOR = "PRIOR"  # 앱에 등록하기 전에 이미 받은 보증금
    DOWN_PAYMENT = "DOWN_PAYMENT"  # 계약금
    INTERIM = "INTERIM"  # 중도금
    BALANCE = "BALANCE"  # 잔금
    INCREASE = "INCREASE"  # 갱신 때 늘어난 금액
    DECREASE_REFUND = "DECREASE_REFUND"  # 갱신 때 줄어 돌려준 금액
    FINAL_REFUND = "FINAL_REFUND"  # 만기·퇴실 때 돌려준 금액
    TRANSFER_IN = "TRANSFER_IN"  # 갱신: 이전 계약에서 넘겨받음 (자동 생성)
    TRANSFER_OUT = "TRANSFER_OUT"  # 갱신: 새 계약으로 넘김 (자동 생성)
    OTHER = "OTHER"  # 위에 맞지 않는 정리. 방향을 직접 고른다


# 종류마다 방향이 정해져 있다. OTHER 만 사용자가 고른다.
DEPOSIT_KIND_DIRECTION: dict[DepositEntryKind, DepositDirection | None] = {
    DepositEntryKind.PRIOR: DepositDirection.IN,
    DepositEntryKind.DOWN_PAYMENT: DepositDirection.IN,
    DepositEntryKind.INTERIM: DepositDirection.IN,
    DepositEntryKind.BALANCE: DepositDirection.IN,
    DepositEntryKind.INCREASE: DepositDirection.IN,
    DepositEntryKind.TRANSFER_IN: DepositDirection.IN,
    DepositEntryKind.DECREASE_REFUND: DepositDirection.OUT,
    DepositEntryKind.FINAL_REFUND: DepositDirection.OUT,
    DepositEntryKind.TRANSFER_OUT: DepositDirection.OUT,
    DepositEntryKind.OTHER: None,
}


class ChargeType(StrEnum):
    """청구 종류. §3.1.1 에 따라 월세와 관리비는 각각 별도 청구 건으로 생성한다."""

    RENT = "RENT"
    MAINTENANCE = "MAINTENANCE"


class ReceiptMethod(StrEnum):
    """수납 방식."""

    BANK_TRANSFER = "BANK_TRANSFER"
    CASH = "CASH"
    CARD = "CARD"
    OTHER = "OTHER"


class MaintenanceStatus(StrEnum):
    """수리 상태. 기획서 §8.3."""

    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


class BankTxSource(StrEnum):
    """입금 자료의 수집 경로. 기획서 §6.1."""

    MANUAL = "MANUAL"
    ANDROID_NOTIFICATION = "ANDROID_NOTIFICATION"
    SMS = "SMS"
    OPEN_BANKING = "OPEN_BANKING"


class BankTxReviewStatus(StrEnum):
    """입금 검토 상태. 기획서 §5.5 '입금 검토 목록'의 탭과 대응한다."""

    UNREVIEWED = "UNREVIEWED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    MATCHED = "MATCHED"
    IGNORED = "IGNORED"
