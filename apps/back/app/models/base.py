"""SQLAlchemy 공통 기반.

기획서 §8.3 무결성 규칙 중 이 모듈이 담당하는 것:
- 원화 금액은 부동소수점을 쓰지 않는다 -> `Won` = BIGINT(정수 원 단위)
- 업무 날짜와 실제 시각을 구분한다 -> `date` 와 `datetime(timezone=True)` 를 분리
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, MetaData, func, text
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 제약조건 이름을 DB 자동 생성에 맡기면 Alembic 이 나중에 이름으로 제약을 찾지 못해
# downgrade/alter 가 깨진다. 규칙을 고정한다.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    type_annotation_map = {
        uuid.UUID: PgUUID(as_uuid=True),
        # 기본 DateTime 은 timezone 없이 매핑되므로 명시적으로 timestamptz 로 고정한다.
        datetime: DateTime(timezone=True),
        date: Date(),
    }


# 원화 금액. 정수 원 단위이며 음수를 허용하지 않는 컬럼에는 별도 CHECK 를 건다.
# BIGINT 를 쓰는 이유: INTEGER 상한이 21억이라 고액 보증금에서 넘칠 수 있고,
# Python/JSON 쪽에는 BIGINT 로 인한 직렬화 부담이 없다.
Won = Annotated[int, mapped_column(BigInteger)]


def uuid_pk() -> Mapped[uuid.UUID]:
    """시간순 정렬이 되는 UUIDv7 기본키.

    Python 측 default 로 uuid7 을 써서 인덱스 지역성을 확보하고,
    SQL 콘솔에서 직접 INSERT 하는 경우를 위해 server_default 도 함께 둔다.
    """
    return mapped_column(
        primary_key=True,
        default=uuid.uuid7,
        server_default=text("gen_random_uuid()"),
    )


def owner_fk() -> Mapped[uuid.UUID]:
    """profiles.id 를 가리키는 소유자 컬럼.

    하위 테이블들은 이 컬럼과 부모 키를 묶은 복합 외래키로 소유자 일관성을 강제한다.
    """
    return mapped_column(
        ForeignKey("profiles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )


class TimestampMixin:
    """생성/수정 시각.

    updated_at 의 onupdate 는 ORM 경로에서만 동작한다. SQL 콘솔에서 직접 UPDATE 해도
    갱신되도록 초기 마이그레이션에서 DB 트리거(set_updated_at)를 함께 건다.
    """

    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now(), nullable=False
    )
