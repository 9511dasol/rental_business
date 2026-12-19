"""임차인과 계약. 기획서 §5.4.

여러 부모를 복합 외래키로 참조하는 테이블은 relationship 을 viewonly 로 둔다.
owner_id 가 여러 외래키에 동시에 참여하기 때문에, 쓰기 가능한 relationship 을
여러 개 두면 SQLAlchemy 가 같은 컬럼을 서로 덮어쓰려 한다. 쓰기는 항상 FK 컬럼에
명시적으로 한다.
"""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, Won, owner_fk, uuid_pk
from app.models.enums import LeaseStatus, LeaseType, VatMode, pg_enum
from app.models.property import Unit


class Tenant(Base, TimestampMixin):
    """임차인. 계약이 끝나도 이력 보존을 위해 삭제하지 않는다(§8.3)."""

    __tablename__ = "tenants"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        CheckConstraint("business_reg_no ~ '^[0-9]{10}$'", name="business_reg_no_format"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = owner_fk()

    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(30))
    memo: Mapped[str | None] = mapped_column(Text)

    # 상가 임차인(사업자)의 정보. 세금계산서 발행 대상 목록에 쓴다(§3.1.5). 둘 다 선택이다.
    # 주민번호는 받지 않는다(D-039).
    business_name: Mapped[str | None] = mapped_column(String(100))
    # 하이픈 없는 10자리. 형식과 검증번호는 API 에서 확인한다.
    business_reg_no: Mapped[str | None] = mapped_column(String(10))


class Lease(Base, TimestampMixin):
    """계약. 금액의 원본이며 Charge 생성의 기준이다(§3.1.1).

    보증금 금액은 이 행에 두고, 실제로 받고 돌려준 기록은 DepositEntry 에 둔다(§3.1.6).
    재계약은 행을 덮어쓰지 않고 새 행을 만들어 previous_lease_id 로 잇는다(§5.4).
    계약 유형은 만든 뒤 바꾸지 않는다. 전세를 월세로 바꾸는 것은 갱신(새 계약)이다.
    """

    __tablename__ = "leases"
    __table_args__ = (
        UniqueConstraint("id", "owner_id"),
        ForeignKeyConstraint(
            ["unit_id", "owner_id"], ["units.id", "units.owner_id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "owner_id"], ["tenants.id", "tenants.owner_id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["previous_lease_id", "owner_id"],
            ["leases.id", "leases.owner_id"],
            ondelete="SET NULL",
        ),
        # §3.1.2 납기일은 1~31 중 하나이며, 해당 월에 없는 날짜는 애플리케이션이 말일로 보정한다.
        CheckConstraint("payment_day BETWEEN 1 AND 31", name="payment_day_range"),
        CheckConstraint("end_date >= start_date", name="period_order"),
        CheckConstraint("deposit >= 0", name="deposit_nonneg"),
        CheckConstraint("monthly_rent >= 0", name="monthly_rent_nonneg"),
        CheckConstraint("maintenance_fee >= 0", name="maintenance_fee_nonneg"),
        # §3.1.6 전세는 월세가 없고 보증금이 있다.
        CheckConstraint(
            "lease_type <> 'JEONSE' OR (monthly_rent = 0 AND deposit > 0)",
            name="jeonse_terms",
        ),
        # 대시보드의 '계약 만료 예정' 조회용.
        Index("ix_leases_owner_status_end", "owner_id", "status", "end_date"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    unit_id: Mapped[uuid.UUID] = mapped_column(index=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(index=True)
    previous_lease_id: Mapped[uuid.UUID | None]

    lease_type: Mapped[LeaseType] = mapped_column(
        pg_enum(LeaseType, "lease_type"),
        default=LeaseType.MONTHLY,
        server_default=LeaseType.MONTHLY.value,
    )

    deposit: Mapped[Won]
    monthly_rent: Mapped[Won]
    maintenance_fee: Mapped[Won]

    # §3.1.5 부가세 설정. 바꾸면 그 뒤에 생기는 청구부터 적용된다.
    rent_vat_mode: Mapped[VatMode] = mapped_column(
        pg_enum(VatMode, "vat_mode"), default=VatMode.NONE, server_default=VatMode.NONE.value
    )
    maintenance_vat_mode: Mapped[VatMode] = mapped_column(
        pg_enum(VatMode, "vat_mode"), default=VatMode.NONE, server_default=VatMode.NONE.value
    )

    start_date: Mapped[date]
    end_date: Mapped[date]
    payment_day: Mapped[int] = mapped_column(SmallInteger)

    status: Mapped[LeaseStatus] = mapped_column(
        pg_enum(LeaseStatus, "lease_status"), default=LeaseStatus.DRAFT
    )
    memo: Mapped[str | None] = mapped_column(Text)

    unit: Mapped[Unit] = relationship(viewonly=True)
    tenant: Mapped[Tenant] = relationship(viewonly=True)
