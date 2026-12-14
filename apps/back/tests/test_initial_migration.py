"""초기 마이그레이션이 모델 정의와 일치하는지 검증한다.

0001_init 은 autogenerate 대신 모델에서 뽑은 DDL 을 담고 있다. 모델만 고치고
마이그레이션을 깜빡하면 조용히 어긋나므로 여기서 막는다. DB 접속은 필요 없다.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from sqlalchemy import create_mock_engine

from app.models import Base

API_ROOT = Path(__file__).resolve().parent.parent
MIGRATION_PATH = API_ROOT / "alembic" / "versions" / "0001_init.py"


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_0001", MIGRATION_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _normalize(statement: str) -> str:
    """들여쓰기/줄바꿈 차이를 무시하고 비교하기 위한 정규화."""
    return re.sub(r"\s+", " ", statement).strip().rstrip(";").strip()


def _ddl_from_models() -> list[str]:
    statements: list[str] = []

    def collect(sql, *_args, **_kwargs) -> None:
        text = str(sql.compile(dialect=engine.dialect)).strip()
        if text:
            statements.append(text)

    engine = create_mock_engine("postgresql://", collect)
    tables = [t for t in Base.metadata.sorted_tables if t.schema != "auth"]
    Base.metadata.create_all(engine, tables=tables, checkfirst=False)
    return statements


def test_migration_ddl_matches_models() -> None:
    migration = _load_migration()
    # 정렬해서 비교한다. SQLAlchemy 의 table.indexes 가 set 이라 CREATE INDEX 의
    # 순서가 실행마다 달라지기 때문이다. 테이블 간 의존 순서는 양쪽 모두
    # sorted_tables 를 따르므로 내용만 맞으면 된다.
    from_migration = sorted(_normalize(s) for s in migration._statements(migration.SCHEMA_SQL))
    from_models = sorted(_normalize(s) for s in _ddl_from_models())

    assert from_migration == from_models, (
        "0001_init.py 의 SCHEMA_SQL 이 app/models 와 다릅니다.\n"
        "`uv run python scripts/dump_ddl.py` 결과로 갱신하세요."
    )


def test_table_lists_cover_every_model() -> None:
    """TABLES / TABLES_WITH_UPDATED_AT 목록에 빠진 테이블이 없어야 한다.

    빠지면 RLS 가 안 켜지거나 updated_at 트리거가 안 걸린 채로 넘어간다.
    """
    migration = _load_migration()
    model_tables = {t.name for t in Base.metadata.sorted_tables if t.schema != "auth"}

    assert set(migration.TABLES) == model_tables

    expected_with_updated_at = {
        t.name
        for t in Base.metadata.sorted_tables
        if t.schema != "auth" and "updated_at" in t.columns
    }
    assert set(migration.TABLES_WITH_UPDATED_AT) == expected_with_updated_at


def test_enum_type_list_matches_models() -> None:
    migration = _load_migration()
    model_enums = {
        column.type.name
        for table in Base.metadata.sorted_tables
        for column in table.columns
        if getattr(column.type, "name", None) and hasattr(column.type, "enums")
    }
    assert set(migration.ENUM_TYPES) == model_enums
