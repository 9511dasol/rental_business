"""사용자 식별.

Supabase Auth 가 `auth.users` 를 소유한다. 우리는 그 행을 수정하지 않고
`public.profiles` 로 확장만 한다(Supabase 공식 패턴).

`auth.users` 는 FK 해석을 위해 메타데이터에 최소 형태로만 선언한다.
Alembic 이 이 테이블을 생성/삭제하려 들지 않도록 alembic/env.py 에서
auth 스키마를 autogenerate 대상에서 제외한다.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Column, ForeignKey, String, Table
from sqlalchemy.dialects.postgresql import UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

# Supabase 소유 테이블. 읽기 전용으로 취급하며 마이그레이션 대상이 아니다.
auth_users = Table(
    "users",
    Base.metadata,
    Column("id", PgUUID(as_uuid=True), primary_key=True),
    schema="auth",
    info={"supabase_managed": True},
)


class Profile(Base, TimestampMixin):
    """임대사업자 계정. 기획서 §8.2 의 User 를 Supabase Auth 에 맞춰 대체한다.

    모든 업무 데이터의 `owner_id` 가 이 테이블을 가리킨다(§3.1 초기 사용자 규칙).
    행 생성은 auth.users INSERT 트리거가 담당한다(초기 마이그레이션 참조).
    """

    __tablename__ = "profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    display_name: Mapped[str | None] = mapped_column(String(100))
    # 수납 안내 등에 쓸 연락처. 임차인 연락처와는 별개다.
    phone: Mapped[str | None] = mapped_column(String(30))
