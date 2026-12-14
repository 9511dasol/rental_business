"""alembic_version 잠금 및 public 기본 권한 회수

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-12

0001에서 놓친 것을 메운다.

`alembic_version`은 Alembic이 직접 만드는 테이블이라 0001의 TABLES 목록에 없었고,
그래서 RLS 활성화와 권한 회수를 건너뛰었다. 그 결과 Supabase의 기본 권한
(anon/authenticated에 7개 권한씩)이 그대로 남아 있었다.

왜 문제인가: Data API가 켜져 있으면 anon 키로 이 테이블의 행을 지우거나 바꿀 수
있다. 그러면 Alembic이 "마이그레이션이 안 된 DB"로 판단해 이미 있는 테이블을 다시
만들려 하고, 다음 배포가 깨진다. 데이터 유출보다 운영 사고에 가까운 위험이다.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON TABLE public.alembic_version FROM anon, authenticated")
    op.execute("GRANT ALL ON TABLE public.alembic_version TO service_role")

    # 같은 누락이 반복되지 않도록 구조적으로 막는다.
    # 앞으로 이 역할이 public에 만드는 테이블에는 anon/authenticated 권한이 붙지 않는다.
    # (테이블마다 REVOKE를 기억해야 하는 방식은 언젠가 또 빠뜨린다)
    #
    # 범위 주의: 이 설정은 마이그레이션을 실행하는 역할이 만드는 테이블에만 적용된다.
    # 대시보드에서 다른 역할로 만든 테이블에는 영향이 없다. 우리 구조에서는
    # 프론트가 Supabase에 직접 접근하지 않으므로(D-016) 이게 맞는 기본값이다.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated"
    )


def downgrade() -> None:
    # 주의: 이 downgrade는 anon/authenticated 접근을 '다시 열어준다'. 0001 직후의
    # 상태로 되돌린다는 뜻이며, 운영 중인 DB에서 단독으로 실행할 이유는 없다.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated"
    )
    op.execute("ALTER TABLE public.alembic_version DISABLE ROW LEVEL SECURITY")
    op.execute("GRANT ALL ON TABLE public.alembic_version TO anon, authenticated")
