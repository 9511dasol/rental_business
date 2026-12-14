"""건물과 호실. 기획서 §5.2, §5.3.

소유자 격리 방식: 최상위 테이블(buildings)만 profiles 를 직접 참조하고,
하위 테이블은 (부모키, owner_id) 복합 외래키로 부모의 소유자를 그대로 상속한다.
이렇게 하면 서로 다른 소유자의 행을 엮는 것이 DB 수준에서 불가능해진다.
FastAPI 가 service role 로 접속해 RLS 를 우회하므로, 이 복합 외래키가 실질적인 방어선이다.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, Won, owner_fk, uuid_pk
from app.models.enums import BuildingType, pg_enum


class Building(Base, TimestampMixin):
    """건물. 네 가지 부동산 유형을 Property 별도 모델 없이 type 으로 구분한다(결정 D-006)."""

    __tablename__ = "buildings"
    __table_args__ = (
        # 하위 테이블의 복합 외래키 대상.
        UniqueConstraint("id", "owner_id"),
        CheckConstraint(
            "built_year IS NULL OR built_year BETWEEN 1900 AND 2200", name="built_year"
        ),
        CheckConstraint("parking_count IS NULL OR parking_count >= 0", name="parking_count"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = owner_fk()

    type: Mapped[BuildingType] = mapped_column(pg_enum(BuildingType, "building_type"))
    name: Mapped[str] = mapped_column(String(100))
    address: Mapped[str] = mapped_column(String(300))
    built_year: Mapped[int | None] = mapped_column(SmallInteger)
    parking_count: Mapped[int | None] = mapped_column(SmallInteger)
    memo: Mapped[str | None] = mapped_column(Text)

    units: Mapped[list[Unit]] = relationship(
        back_populates="building", cascade="all, delete-orphan"
    )


class Unit(Base, TimestampMixin):
    """호실. 상가를 포함한 공통 명칭으로 Unit 을 쓴다(기획서 §4.3).

    공실의 '희망 조건'(asking_*)과 실제 계약 금액은 다른 개념이다. 실제 금액은
    Lease 에만 보관한다(§5.3).
    """

    __tablename__ = "units"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(
            ["building_id", "owner_id"],
            ["buildings.id", "buildings.owner_id"],
            ondelete="CASCADE",
        ),
        # §8.3 호실 번호는 같은 건물 안에서 유일하다.
        UniqueConstraint("building_id", "label"),
        CheckConstraint(
            "asking_deposit IS NULL OR asking_deposit >= 0", name="asking_deposit_nonneg"
        ),
        CheckConstraint("asking_rent IS NULL OR asking_rent >= 0", name="asking_rent_nonneg"),
        CheckConstraint(
            "asking_maintenance_fee IS NULL OR asking_maintenance_fee >= 0",
            name="asking_fee_nonneg",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    building_id: Mapped[uuid.UUID] = mapped_column(index=True)

    label: Mapped[str] = mapped_column(String(30))
    floor: Mapped[int | None] = mapped_column(SmallInteger)
    area_m2: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    memo: Mapped[str | None] = mapped_column(Text)

    # --- 공실 정보 (§5.3) ---
    # 직전 계약 종료일과 실제 공실 시작일은 다를 수 있으므로 별도로 기록한다.
    vacancy_started_at: Mapped[date | None]
    asking_deposit: Mapped[Won | None]
    asking_rent: Mapped[Won | None]
    asking_maintenance_fee: Mapped[Won | None]

    building: Mapped[Building] = relationship(back_populates="units")
