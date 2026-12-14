"""모델 메타데이터로부터 Postgres DDL 을 출력한다.

DB 에 접속하지 않는다. 용도는 두 가지다.
  1. 모델 정의가 실제로 컴파일되는지 검증한다.
  2. 초기 마이그레이션에 넣을 DDL 을 손으로 옮겨 적지 않고 그대로 뽑는다.

    uv run python scripts/dump_ddl.py > schema.sql
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_mock_engine  # noqa: E402

from app.models import Base  # noqa: E402

# auth.users 는 Supabase 소유다. FK 해석용으로만 선언했으므로 DDL 에서 제외한다.
EXCLUDED_SCHEMAS = {"auth"}


def main() -> None:
    statements: list[str] = []

    def collect(sql, *_args, **_kwargs) -> None:
        text = str(sql.compile(dialect=engine.dialect)).strip()
        if text:
            statements.append(text + ";")

    engine = create_mock_engine("postgresql://", collect)

    tables = [t for t in Base.metadata.sorted_tables if t.schema not in EXCLUDED_SCHEMAS]
    Base.metadata.create_all(engine, tables=tables, checkfirst=False)

    print("\n\n".join(statements))


if __name__ == "__main__":
    main()
