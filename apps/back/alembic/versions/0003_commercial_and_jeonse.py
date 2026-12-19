"""상가 부가세와 전세·보증금 기록 (기획서 §3.1.5, §3.1.6, 결정 D-044·D-045)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20

바뀌는 것:
  - leases: 계약 유형(lease_type), 월세·관리비 부가세 설정(rent_vat_mode, maintenance_vat_mode),
    전세 조건 CHECK
  - charges: 부가세액(vat_amount)과 만들 때의 부가세 방식(vat_mode)
  - tenants: 상호(business_name), 사업자등록번호(business_reg_no)
  - deposit_entries: 새 테이블. 보증금을 받고 돌려준 기록

기존 행:
  - 계약은 모두 MONTHLY, 부가세 NONE 으로 채운다. 월세 0원으로 저장해 둔 전세 계약이 있다면
    월세로 분류된다. 2026-12-20 기준으로 실제 고객 데이터는 없다(스모크 테스트 잔여 0건).
  - 청구는 부가세 0원, NONE 으로 채운다. 금액은 바뀌지 않는다.

본문의 SQL 은 app/models 에서 `scripts/dump_ddl.py` 로 뽑은 것과 같다.
tests/test_migrations.py 가 새 테이블의 DDL 이 모델과 같은지 확인한다.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


NEW_ENUM_TYPES = ["vat_mode", "lease_type", "deposit_entry_kind", "deposit_direction"]
NEW_TABLES = ["deposit_entries"]
NEW_TABLES_WITH_UPDATED_AT = ["deposit_entries"]

ENUM_SQL = """
CREATE TYPE vat_mode AS ENUM ('NONE', 'EXCLUSIVE', 'INCLUSIVE');

CREATE TYPE lease_type AS ENUM ('MONTHLY', 'JEONSE');

CREATE TYPE deposit_entry_kind AS ENUM ('PRIOR', 'DOWN_PAYMENT', 'INTERIM', 'BALANCE', 'INCREASE', 'DECREASE_REFUND', 'FINAL_REFUND', 'TRANSFER_IN', 'TRANSFER_OUT', 'OTHER');

CREATE TYPE deposit_direction AS ENUM ('IN', 'OUT');
"""

ALTER_SQL = """
ALTER TABLE leases ADD COLUMN lease_type lease_type DEFAULT 'MONTHLY' NOT NULL;

ALTER TABLE leases ADD COLUMN rent_vat_mode vat_mode DEFAULT 'NONE' NOT NULL;

ALTER TABLE leases ADD COLUMN maintenance_vat_mode vat_mode DEFAULT 'NONE' NOT NULL;

ALTER TABLE leases ADD CONSTRAINT ck_leases_jeonse_terms CHECK (lease_type <> 'JEONSE' OR (monthly_rent = 0 AND deposit > 0));

ALTER TABLE charges ADD COLUMN vat_amount BIGINT DEFAULT 0 NOT NULL;

ALTER TABLE charges ADD COLUMN vat_mode vat_mode DEFAULT 'NONE' NOT NULL;

ALTER TABLE charges ADD CONSTRAINT ck_charges_vat_within_amount CHECK (vat_amount >= 0 AND vat_amount <= amount);

ALTER TABLE charges ADD CONSTRAINT ck_charges_vat_none_is_zero CHECK (vat_mode <> 'NONE' OR vat_amount = 0);

ALTER TABLE tenants ADD COLUMN business_name VARCHAR(100);

ALTER TABLE tenants ADD COLUMN business_reg_no VARCHAR(10);

ALTER TABLE tenants ADD CONSTRAINT ck_tenants_business_reg_no_format CHECK (business_reg_no ~ '^[0-9]{10}$');
"""

TABLE_SQL = """
CREATE TABLE deposit_entries (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	lease_id UUID NOT NULL,
	counterpart_id UUID,
	kind deposit_entry_kind NOT NULL,
	direction deposit_direction NOT NULL,
	amount BIGINT NOT NULL,
	due_date DATE,
	occurred_on DATE,
	memo TEXT,
	canceled_at TIMESTAMP WITH TIME ZONE,
	canceled_reason TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_deposit_entries PRIMARY KEY (id),
	CONSTRAINT uq_deposit_entries_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_deposit_entries_lease_id_owner_id FOREIGN KEY(lease_id, owner_id) REFERENCES leases (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT fk_deposit_entries_counterpart_id_owner_id FOREIGN KEY(counterpart_id, owner_id) REFERENCES deposit_entries (id, owner_id),
	CONSTRAINT ck_deposit_entries_amount_positive CHECK (amount > 0),
	CONSTRAINT ck_deposit_entries_has_date CHECK (occurred_on IS NOT NULL OR due_date IS NOT NULL),
	CONSTRAINT ck_deposit_entries_kind_direction CHECK ((kind IN ('PRIOR', 'DOWN_PAYMENT', 'INTERIM', 'BALANCE', 'INCREASE', 'TRANSFER_IN') AND direction = 'IN') OR (kind IN ('DECREASE_REFUND', 'FINAL_REFUND', 'TRANSFER_OUT') AND direction = 'OUT') OR kind = 'OTHER')
);

CREATE INDEX ix_deposit_entries_owner_lease ON deposit_entries (owner_id, lease_id);
"""


def _statements(sql: str) -> list[str]:
    """빈 줄로 나눈 문장들. asyncpg 는 한 번에 여러 문장을 보내는 것을 싫어한다(0001 과 같음)."""
    return [chunk.strip().rstrip(";") for chunk in sql.split("\n\n") if chunk.strip()]


def upgrade() -> None:
    for sql in (ENUM_SQL, ALTER_SQL, TABLE_SQL):
        for statement in _statements(sql):
            op.execute(statement)

    # 0001 의 set_updated_at() 함수를 그대로 쓴다.
    for table in NEW_TABLES_WITH_UPDATED_AT:
        op.execute(
            f"CREATE TRIGGER trg_{table}_set_updated_at "
            f"BEFORE UPDATE ON public.{table} "
            f"FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
        )

    # 0001 과 같은 잠금. 0002 의 기본 권한 회수가 있어도 명시적으로 한 번 더 건다.
    for table in NEW_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM anon, authenticated")
        op.execute(f"GRANT ALL ON TABLE public.{table} TO service_role")


def downgrade() -> None:
    for table in NEW_TABLES_WITH_UPDATED_AT:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_set_updated_at ON public.{table}")
    for table in reversed(NEW_TABLES):
        op.execute(f"DROP TABLE IF EXISTS public.{table}")

    op.execute("ALTER TABLE tenants DROP CONSTRAINT IF EXISTS ck_tenants_business_reg_no_format")
    op.execute("ALTER TABLE tenants DROP COLUMN IF EXISTS business_reg_no")
    op.execute("ALTER TABLE tenants DROP COLUMN IF EXISTS business_name")

    op.execute("ALTER TABLE charges DROP CONSTRAINT IF EXISTS ck_charges_vat_none_is_zero")
    op.execute("ALTER TABLE charges DROP CONSTRAINT IF EXISTS ck_charges_vat_within_amount")
    op.execute("ALTER TABLE charges DROP COLUMN IF EXISTS vat_mode")
    op.execute("ALTER TABLE charges DROP COLUMN IF EXISTS vat_amount")

    op.execute("ALTER TABLE leases DROP CONSTRAINT IF EXISTS ck_leases_jeonse_terms")
    op.execute("ALTER TABLE leases DROP COLUMN IF EXISTS maintenance_vat_mode")
    op.execute("ALTER TABLE leases DROP COLUMN IF EXISTS rent_vat_mode")
    op.execute("ALTER TABLE leases DROP COLUMN IF EXISTS lease_type")

    for enum_type in reversed(NEW_ENUM_TYPES):
        op.execute(f"DROP TYPE IF EXISTS {enum_type}")
