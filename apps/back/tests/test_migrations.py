"""마이그레이션을 차례로 적용한 결과가 모델 정의와 같은지 검증한다. DB 접속은 필요 없다.

0001 은 모델에서 뽑은 CREATE 문을, 0003 은 ALTER 문과 새 테이블의 CREATE 문을 담고 있다.
모델만 고치고 마이그레이션을 깜빡하면 조용히 어긋나므로, 문장을 글자 그대로 모아
'0001 + 0003 을 적용했을 때의 테이블 정의'를 만들고 모델의 DDL 과 비교한다.

0002 는 권한만 다루므로 여기서 볼 것이 없다. 실제 DB 와의 대조는 `alembic check` 로 한다.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from sqlalchemy import create_mock_engine

from app.models import Base

VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"


def _load(file_name: str):
    spec = importlib.util.spec_from_file_location(file_name, VERSIONS / file_name)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


M0001 = _load("0001_init.py")
M0003 = _load("0003_commercial_and_jeonse.py")


def _normalize(statement: str) -> str:
    """들여쓰기/줄바꿈 차이를 무시한다."""
    return re.sub(r"\s+", " ", statement).strip().rstrip(";").strip()


def _model_statements() -> list[str]:
    statements: list[str] = []

    def collect(sql, *_args, **_kwargs) -> None:
        text = str(sql.compile(dialect=engine.dialect)).strip()
        if text:
            statements.append(text)

    engine = create_mock_engine("postgresql://", collect)
    tables = [t for t in Base.metadata.sorted_tables if t.schema != "auth"]
    Base.metadata.create_all(engine, tables=tables, checkfirst=False)
    return statements


TABLE_RE = re.compile(r"^CREATE TABLE (\w+) \((.*)\)$", re.S)


def _table_items(statement: str) -> tuple[str, set[str]]:
    """CREATE TABLE 문을 (테이블 이름, 컬럼·제약 정의 집합)으로 나눈다.

    정의는 한 줄에 하나씩이고 쉼표로 끝난다(SQLAlchemy 출력과 0001 의 형식).
    """
    match = TABLE_RE.match(statement.strip().rstrip(";").strip())
    assert match, statement[:80]
    name, body = match.groups()
    items = {_normalize(line).rstrip(",").strip() for line in body.splitlines()}
    return name, {item for item in items if item}


ALTER_RE = re.compile(r"^ALTER TABLE (\w+) ADD (?:COLUMN )?(.*)$", re.S)


def _schema_after_migrations() -> tuple[dict[str, set[str]], set[str]]:
    """(테이블별 정의, 그 밖의 문장 집합). 그 밖의 문장은 CREATE TYPE / CREATE INDEX."""
    tables: dict[str, set[str]] = {}
    others: set[str] = set()
    statements = M0001._statements(M0001.SCHEMA_SQL) + [
        s for sql in (M0003.ENUM_SQL, M0003.TABLE_SQL) for s in M0003._statements(sql)
    ]
    for statement in statements:
        if statement.startswith("CREATE TABLE"):
            name, items = _table_items(statement)
            tables[name] = items
        else:
            others.add(_normalize(statement))
    for statement in M0003._statements(M0003.ALTER_SQL):
        match = ALTER_RE.match(statement)
        assert match, statement
        name, item = match.groups()
        tables[name].add(_normalize(item))
    return tables, others


def _schema_from_models() -> tuple[dict[str, set[str]], set[str]]:
    tables: dict[str, set[str]] = {}
    others: set[str] = set()
    for statement in _model_statements():
        if statement.startswith("CREATE TABLE"):
            name, items = _table_items(statement)
            tables[name] = items
        else:
            others.add(_normalize(statement))
    return tables, others


def test_migrations_produce_model_schema() -> None:
    migrated_tables, migrated_others = _schema_after_migrations()
    model_tables, model_others = _schema_from_models()

    assert set(migrated_tables) == set(model_tables), "테이블 목록이 다릅니다."
    for name in model_tables:
        missing = model_tables[name] - migrated_tables[name]
        extra = migrated_tables[name] - model_tables[name]
        assert not missing and not extra, (
            f"{name}: 마이그레이션에 없는 정의 {sorted(missing)}, "
            f"모델에 없는 정의 {sorted(extra)}.\n"
            "`uv run python scripts/dump_ddl.py` 결과로 마이그레이션을 맞추세요."
        )
    assert migrated_others == model_others, (
        f"타입·인덱스가 다릅니다. 마이그레이션에만: {sorted(migrated_others - model_others)}, "
        f"모델에만: {sorted(model_others - migrated_others)}"
    )


def test_table_lists_cover_every_model() -> None:
    """RLS·권한 회수·updated_at 트리거 목록에 빠진 테이블이 없어야 한다.

    빠지면 RLS 가 안 켜지거나 updated_at 트리거가 안 걸린 채로 넘어간다.
    """
    model_tables = {t.name for t in Base.metadata.sorted_tables if t.schema != "auth"}
    assert set(M0001.TABLES) | set(M0003.NEW_TABLES) == model_tables

    expected_with_updated_at = {
        t.name
        for t in Base.metadata.sorted_tables
        if t.schema != "auth" and "updated_at" in t.columns
    }
    assert (
        set(M0001.TABLES_WITH_UPDATED_AT) | set(M0003.NEW_TABLES_WITH_UPDATED_AT)
        == expected_with_updated_at
    )


def test_enum_type_list_matches_models() -> None:
    model_enums = {
        column.type.name
        for table in Base.metadata.sorted_tables
        for column in table.columns
        if getattr(column.type, "name", None) and hasattr(column.type, "enums")
    }
    assert set(M0001.ENUM_TYPES) | set(M0003.NEW_ENUM_TYPES) == model_enums
