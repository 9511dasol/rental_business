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
