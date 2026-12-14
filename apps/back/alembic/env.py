"""Alembic 실행 환경 (async).

이 파일에서 가장 중요한 것은 autogenerate 필터다.
Supabase 프로젝트의 DB 에는 우리 테이블 말고도 auth / storage / realtime 등
플랫폼이 소유한 스키마와, public 안에 확장이 만든 테이블이 섞여 있다.
Alembic 은 기본적으로 "메타데이터에 없는 테이블 = 지워야 할 잔재"로 보고
drop_table 을 생성하므로, 필터 없이 autogenerate 를 돌리면 Supabase 의
인증 테이블을 지우는 마이그레이션이 만들어진다.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig
from typing import Any

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.config import get_settings

# 모든 모델을 Base.metadata 에 등록한다. 이 import 가 빠지면 테이블이 조용히 누락된다.
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url)

target_metadata = Base.metadata

# Supabase 플랫폼이 소유하는 스키마. 우리가 생성/수정/삭제하지 않는다.
SUPABASE_MANAGED_SCHEMAS = frozenset(
    {
        "auth",
        "storage",
        "realtime",
        "_realtime",
        "graphql",
        "graphql_public",
        "extensions",
        "vault",
        "pgsodium",
        "pgsodium_masks",
        "pgbouncer",
        "supabase_functions",
        "supabase_migrations",
        "cron",
        "net",
        "_analytics",
        "information_schema",
        "pg_catalog",
        "pg_toast",
    }
)


def include_name(name: str | None, type_: str, parent_names: dict[str, Any]) -> bool:
    if type_ == "schema":
        # None 은 기본 스키마(public)를 뜻한다. "public" 문자열이 아니라 None 으로 온다.
        return name is None or name == "public"

    if type_ == "table":
        if parent_names.get("schema_name") in SUPABASE_MANAGED_SCHEMAS:
            return False
        # 메타데이터에 선언한 테이블만 본다. public 안의 확장 테이블
        # (예: postgis 의 spatial_ref_sys, pg_cron 의 job)을 DROP 하지 않기 위한 화이트리스트.
        return parent_names["schema_qualified_table_name"] in target_metadata.tables

    return True


def include_object(obj: Any, name: str, type_: str, reflected: bool, compare_to: Any) -> bool:
    # auth.users 는 FK 해석용으로 메타데이터에 선언만 해둔 것이다.
    # 이 필터가 없으면 Alembic 이 Supabase 의 테이블을 CREATE 하려 든다.
    return getattr(obj, "schema", None) not in SUPABASE_MANAGED_SCHEMAS


def _configure(connection: Connection | None = None, **kwargs: Any) -> None:
    context.configure(
        target_metadata=target_metadata,
        include_name=include_name,
        include_object=include_object,
        # 기본값 False. public 만 보게 해서 Supabase 스키마를 애초에 읽지 않는다.
        include_schemas=False,
        compare_type=True,
        compare_server_default=True,
        version_table_schema=None,
        connection=connection,
        **kwargs,
    )


def run_migrations_offline() -> None:
    """DB 에 붙지 않고 SQL 만 출력한다 (`alembic upgrade head --sql`)."""
    _configure(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    _configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
