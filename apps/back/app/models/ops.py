"""유지보수 · 문서 · 감사 로그. 기획서 §5.6, §8.2.

유지보수와 문서는 MVP 이후 1차 범위지만, 나중에 테이블을 끼워 넣으면 소유자 격리
구조를 다시 손봐야 하므로 스키마에는 지금 포함한다. 화면과 API 는 뒤로 미룬다.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, Won, owner_fk, uuid_pk
from app.models.enums import MaintenanceStatus, pg_enum


class Maintenance(Base, TimestampMixin):
    """수리 건. 건물 공용부면 unit_id 가 비고, 특정 호실이면 채워진다(§5.6)."""

    __tablename__ = "maintenances"
    __table_args__ = (
        ForeignKeyConstraint(
            ["building_id", "owner_id"], ["buildings.id", "buildings.owner_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["unit_id", "owner_id"], ["units.id", "units.owner_id"], ondelete="SET NULL"
        ),
        CheckConstraint("estimated_cost IS NULL OR estimated_cost >= 0", name="estimated_nonneg"),
        CheckConstraint("actual_cost IS NULL OR actual_cost >= 0", name="actual_nonneg"),
        CheckConstraint("completed_at IS NULL OR completed_at >= opened_at", name="period_order"),
        Index("ix_maintenances_owner_status", "owner_id", "status", "opened_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    building_id: Mapped[uuid.UUID] = mapped_column(index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(index=True)

    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[MaintenanceStatus] = mapped_column(
        pg_enum(MaintenanceStatus, "maintenance_status"), default=MaintenanceStatus.OPEN
    )
    vendor: Mapped[str | None] = mapped_column(String(100))
    estimated_cost: Mapped[Won | None]
    actual_cost: Mapped[Won | None]
    opened_at: Mapped[date]
    completed_at: Mapped[date | None]


class Document(Base):
    """첨부파일 메타데이터. 실제 파일은 Supabase Storage 에 두고 storage_key 로 잇는다(§5.6).

    건물/호실/계약 중 어디에 붙었는지는 선택이다. 셋 다 비어 있으면 소유자 단위 문서다.
    """

    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["building_id", "owner_id"], ["buildings.id", "buildings.owner_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["unit_id", "owner_id"], ["units.id", "units.owner_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["lease_id", "owner_id"], ["leases.id", "leases.owner_id"], ondelete="CASCADE"
        ),
        CheckConstraint("byte_size IS NULL OR byte_size >= 0", name="byte_size_nonneg"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = owner_fk()
    building_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    unit_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    lease_id: Mapped[uuid.UUID | None] = mapped_column(index=True)

    storage_key: Mapped[str] = mapped_column(String(500), unique=True)
    file_name: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str | None] = mapped_column(String(120))
    byte_size: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AuditLog(Base):
    """수납 정정 등 주요 변경 기록. 추가만 하고 수정/삭제하지 않는다(§6.3).

    actor_id 는 profiles 를 직접 참조한다. 계정이 지워져도 이력은 남아야 하므로
    nullable 로 두고 ON DELETE SET NULL 로 끊는다.
    """

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_type", "entity_id", "created_at"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("profiles.id", ondelete="SET NULL"), index=True
    )

    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[uuid.UUID]
    reason: Mapped[str | None] = mapped_column(Text)
    # 매칭 근거, 규칙 버전, 변경 전후 값 등 구조화되지 않은 맥락.
    payload: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
