"""초기 스키마 (기획서 §8, §3.1 확정 규칙 반영)

Revision ID: 0001
Revises:
Create Date: 2026-10-07

본문의 CREATE 문은 손으로 쓴 것이 아니라 app/models 에서 기계적으로 뽑은 것이다.
모델을 고치면 `uv run python scripts/dump_ddl.py` 로 다시 뽑아 대조할 수 있다.
(이후의 변경은 autogenerate 로 만든 일반 마이그레이션을 쓴다)

여기에만 있고 모델에는 없는 것:
  - updated_at 자동 갱신 트리거
  - auth.users -> public.profiles 생성 트리거 (Supabase 공식 패턴)
  - RLS 활성화와 anon/authenticated 권한 회수
이 셋은 SQLAlchemy 메타데이터로 표현되지 않으므로 autogenerate 대상이 아니다.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ENUM_TYPES = [
    "bank_tx_source",
    "bank_tx_review_status",
    "charge_type",
    "receipt_method",
    "building_type",
    "lease_status",
    "maintenance_status",
]

# 의존성 순서대로. downgrade 는 이 역순으로 지운다.
TABLES = [
    "profiles",
    "audit_logs",
    "bank_accounts",
    "buildings",
    "tenants",
    "bank_transactions",
    "units",
    "leases",
    "maintenances",
    "receipts",
    "charges",
    "documents",
    "payment_allocations",
]

# updated_at 컬럼이 있는 테이블만. (audit_logs/documents/payment_allocations 는 추가 전용)
TABLES_WITH_UPDATED_AT = [
    "profiles",
    "bank_accounts",
    "buildings",
    "tenants",
    "bank_transactions",
    "units",
    "leases",
    "maintenances",
    "receipts",
    "charges",
]


SCHEMA_SQL = """
CREATE TYPE bank_tx_source AS ENUM ('MANUAL', 'ANDROID_NOTIFICATION', 'SMS', 'OPEN_BANKING');

CREATE TYPE bank_tx_review_status AS ENUM ('UNREVIEWED', 'NEEDS_REVIEW', 'MATCHED', 'IGNORED');

CREATE TYPE charge_type AS ENUM ('RENT', 'MAINTENANCE');

CREATE TYPE receipt_method AS ENUM ('BANK_TRANSFER', 'CASH', 'CARD', 'OTHER');

CREATE TYPE building_type AS ENUM ('VILLA', 'OFFICETEL', 'COMMERCIAL', 'APARTMENT');

CREATE TYPE lease_status AS ENUM ('DRAFT', 'ACTIVE', 'ENDED', 'CANCELLED');

CREATE TYPE maintenance_status AS ENUM ('OPEN', 'IN_PROGRESS', 'COMPLETED');

CREATE TABLE profiles (
	id UUID NOT NULL,
	display_name VARCHAR(100),
	phone VARCHAR(30),
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_profiles PRIMARY KEY (id),
	CONSTRAINT fk_profiles_id FOREIGN KEY(id) REFERENCES auth.users (id) ON DELETE CASCADE
);

CREATE TABLE audit_logs (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	actor_id UUID,
	action VARCHAR(80) NOT NULL,
	entity_type VARCHAR(60) NOT NULL,
	entity_id UUID NOT NULL,
	reason TEXT,
	payload JSONB,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_audit_logs PRIMARY KEY (id),
	CONSTRAINT fk_audit_logs_actor_id FOREIGN KEY(actor_id) REFERENCES profiles (id) ON DELETE SET NULL
);

CREATE INDEX ix_audit_logs_entity ON audit_logs (entity_type, entity_id, created_at);

CREATE INDEX ix_audit_logs_actor_id ON audit_logs (actor_id);

CREATE TABLE bank_accounts (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	label VARCHAR(100) NOT NULL,
	bank_code VARCHAR(10),
	masked_account VARCHAR(50) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_bank_accounts PRIMARY KEY (id),
	CONSTRAINT uq_bank_accounts_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_bank_accounts_owner_id FOREIGN KEY(owner_id) REFERENCES profiles (id) ON DELETE RESTRICT
);

CREATE INDEX ix_bank_accounts_owner_id ON bank_accounts (owner_id);

CREATE TABLE buildings (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	type building_type NOT NULL,
	name VARCHAR(100) NOT NULL,
	address VARCHAR(300) NOT NULL,
	built_year SMALLINT,
	parking_count SMALLINT,
	memo TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_buildings PRIMARY KEY (id),
	CONSTRAINT uq_buildings_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT ck_buildings_built_year CHECK (built_year IS NULL OR built_year BETWEEN 1900 AND 2200),
	CONSTRAINT ck_buildings_parking_count CHECK (parking_count IS NULL OR parking_count >= 0),
	CONSTRAINT fk_buildings_owner_id FOREIGN KEY(owner_id) REFERENCES profiles (id) ON DELETE RESTRICT
);

CREATE INDEX ix_buildings_owner_id ON buildings (owner_id);

CREATE TABLE tenants (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	name VARCHAR(100) NOT NULL,
	phone VARCHAR(30),
	memo TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_tenants PRIMARY KEY (id),
	CONSTRAINT uq_tenants_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_tenants_owner_id FOREIGN KEY(owner_id) REFERENCES profiles (id) ON DELETE RESTRICT
);

CREATE INDEX ix_tenants_owner_id ON tenants (owner_id);

CREATE TABLE bank_transactions (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	bank_account_id UUID NOT NULL,
	source bank_tx_source NOT NULL,
	external_id VARCHAR(120),
	received_at TIMESTAMP WITH TIME ZONE NOT NULL,
	amount BIGINT NOT NULL,
	sender_name VARCHAR(100),
	raw_message TEXT,
	dedup_key VARCHAR(200) NOT NULL,
	review_status bank_tx_review_status NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_bank_transactions PRIMARY KEY (id),
	CONSTRAINT uq_bank_transactions_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_bank_transactions_bank_account_id_owner_id FOREIGN KEY(bank_account_id, owner_id) REFERENCES bank_accounts (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT uq_bank_transactions_bank_account_id_dedup_key UNIQUE (bank_account_id, dedup_key),
	CONSTRAINT uq_bank_transactions_bank_account_id_external_id UNIQUE (bank_account_id, external_id),
	CONSTRAINT ck_bank_transactions_amount_positive CHECK (amount > 0)
);

CREATE INDEX ix_bank_transactions_owner_id ON bank_transactions (owner_id);

CREATE INDEX ix_bank_transactions_owner_review ON bank_transactions (owner_id, review_status, received_at);

CREATE INDEX ix_bank_transactions_bank_account_id ON bank_transactions (bank_account_id);

CREATE TABLE units (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	building_id UUID NOT NULL,
	label VARCHAR(30) NOT NULL,
	floor SMALLINT,
	area_m2 NUMERIC(7, 2),
	memo TEXT,
	vacancy_started_at DATE,
	asking_deposit BIGINT,
	asking_rent BIGINT,
	asking_maintenance_fee BIGINT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_units PRIMARY KEY (id),
	CONSTRAINT uq_units_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_units_building_id_owner_id FOREIGN KEY(building_id, owner_id) REFERENCES buildings (id, owner_id) ON DELETE CASCADE,
	CONSTRAINT uq_units_building_id_label UNIQUE (building_id, label),
	CONSTRAINT ck_units_asking_deposit_nonneg CHECK (asking_deposit IS NULL OR asking_deposit >= 0),
	CONSTRAINT ck_units_asking_rent_nonneg CHECK (asking_rent IS NULL OR asking_rent >= 0),
	CONSTRAINT ck_units_asking_fee_nonneg CHECK (asking_maintenance_fee IS NULL OR asking_maintenance_fee >= 0)
);

CREATE INDEX ix_units_building_id ON units (building_id);

CREATE INDEX ix_units_owner_id ON units (owner_id);

CREATE TABLE leases (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	unit_id UUID NOT NULL,
	tenant_id UUID NOT NULL,
	previous_lease_id UUID,
	deposit BIGINT NOT NULL,
	monthly_rent BIGINT NOT NULL,
	maintenance_fee BIGINT NOT NULL,
	start_date DATE NOT NULL,
	end_date DATE NOT NULL,
	payment_day SMALLINT NOT NULL,
	status lease_status NOT NULL,
	memo TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_leases PRIMARY KEY (id),
	CONSTRAINT uq_leases_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_leases_unit_id_owner_id FOREIGN KEY(unit_id, owner_id) REFERENCES units (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT fk_leases_tenant_id_owner_id FOREIGN KEY(tenant_id, owner_id) REFERENCES tenants (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT fk_leases_previous_lease_id_owner_id FOREIGN KEY(previous_lease_id, owner_id) REFERENCES leases (id, owner_id) ON DELETE SET NULL,
	CONSTRAINT ck_leases_payment_day_range CHECK (payment_day BETWEEN 1 AND 31),
	CONSTRAINT ck_leases_period_order CHECK (end_date >= start_date),
	CONSTRAINT ck_leases_deposit_nonneg CHECK (deposit >= 0),
	CONSTRAINT ck_leases_monthly_rent_nonneg CHECK (monthly_rent >= 0),
	CONSTRAINT ck_leases_maintenance_fee_nonneg CHECK (maintenance_fee >= 0)
);

CREATE INDEX ix_leases_owner_status_end ON leases (owner_id, status, end_date);

CREATE INDEX ix_leases_tenant_id ON leases (tenant_id);

CREATE INDEX ix_leases_owner_id ON leases (owner_id);

CREATE INDEX ix_leases_unit_id ON leases (unit_id);

CREATE TABLE maintenances (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	building_id UUID NOT NULL,
	unit_id UUID,
	title VARCHAR(200) NOT NULL,
	description TEXT,
	status maintenance_status NOT NULL,
	vendor VARCHAR(100),
	estimated_cost BIGINT,
	actual_cost BIGINT,
	opened_at DATE NOT NULL,
	completed_at DATE,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_maintenances PRIMARY KEY (id),
	CONSTRAINT fk_maintenances_building_id_owner_id FOREIGN KEY(building_id, owner_id) REFERENCES buildings (id, owner_id) ON DELETE CASCADE,
	CONSTRAINT fk_maintenances_unit_id_owner_id FOREIGN KEY(unit_id, owner_id) REFERENCES units (id, owner_id) ON DELETE SET NULL,
	CONSTRAINT ck_maintenances_estimated_nonneg CHECK (estimated_cost IS NULL OR estimated_cost >= 0),
	CONSTRAINT ck_maintenances_actual_nonneg CHECK (actual_cost IS NULL OR actual_cost >= 0),
	CONSTRAINT ck_maintenances_period_order CHECK (completed_at IS NULL OR completed_at >= opened_at)
);

CREATE INDEX ix_maintenances_owner_status ON maintenances (owner_id, status, opened_at);

CREATE INDEX ix_maintenances_owner_id ON maintenances (owner_id);

CREATE INDEX ix_maintenances_unit_id ON maintenances (unit_id);

CREATE INDEX ix_maintenances_building_id ON maintenances (building_id);

CREATE TABLE receipts (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	bank_transaction_id UUID,
	received_at TIMESTAMP WITH TIME ZONE NOT NULL,
	amount BIGINT NOT NULL,
	method receipt_method NOT NULL,
	payer_name VARCHAR(100),
	memo TEXT,
	voided_at TIMESTAMP WITH TIME ZONE,
	voided_reason TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_receipts PRIMARY KEY (id),
	CONSTRAINT uq_receipts_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_receipts_bank_transaction_id_owner_id FOREIGN KEY(bank_transaction_id, owner_id) REFERENCES bank_transactions (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT uq_receipts_bank_transaction_id UNIQUE (bank_transaction_id),
	CONSTRAINT ck_receipts_amount_positive CHECK (amount > 0),
	CONSTRAINT fk_receipts_owner_id FOREIGN KEY(owner_id) REFERENCES profiles (id) ON DELETE RESTRICT
);

CREATE INDEX ix_receipts_owner_received ON receipts (owner_id, received_at);

CREATE INDEX ix_receipts_owner_id ON receipts (owner_id);

CREATE TABLE charges (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	lease_id UUID NOT NULL,
	billing_month VARCHAR(7) NOT NULL,
	type charge_type NOT NULL,
	amount BIGINT NOT NULL,
	due_date DATE NOT NULL,
	is_prorated BOOLEAN NOT NULL,
	canceled_at TIMESTAMP WITH TIME ZONE,
	canceled_reason TEXT,
	memo TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_charges PRIMARY KEY (id),
	CONSTRAINT uq_charges_id_owner_id UNIQUE (id, owner_id),
	CONSTRAINT fk_charges_lease_id_owner_id FOREIGN KEY(lease_id, owner_id) REFERENCES leases (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT uq_charges_lease_id_billing_month_type UNIQUE (lease_id, billing_month, type),
	CONSTRAINT ck_charges_amount_nonneg CHECK (amount >= 0),
	CONSTRAINT ck_charges_billing_month_format CHECK (billing_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$')
);

CREATE INDEX ix_charges_owner_month ON charges (owner_id, billing_month);

CREATE INDEX ix_charges_owner_due ON charges (owner_id, due_date);

CREATE INDEX ix_charges_owner_id ON charges (owner_id);

CREATE INDEX ix_charges_lease_id ON charges (lease_id);

CREATE TABLE documents (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	building_id UUID,
	unit_id UUID,
	lease_id UUID,
	storage_key VARCHAR(500) NOT NULL,
	file_name VARCHAR(255) NOT NULL,
	mime_type VARCHAR(120),
	byte_size BIGINT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_documents PRIMARY KEY (id),
	CONSTRAINT fk_documents_building_id_owner_id FOREIGN KEY(building_id, owner_id) REFERENCES buildings (id, owner_id) ON DELETE CASCADE,
	CONSTRAINT fk_documents_unit_id_owner_id FOREIGN KEY(unit_id, owner_id) REFERENCES units (id, owner_id) ON DELETE CASCADE,
	CONSTRAINT fk_documents_lease_id_owner_id FOREIGN KEY(lease_id, owner_id) REFERENCES leases (id, owner_id) ON DELETE CASCADE,
	CONSTRAINT ck_documents_byte_size_nonneg CHECK (byte_size IS NULL OR byte_size >= 0),
	CONSTRAINT fk_documents_owner_id FOREIGN KEY(owner_id) REFERENCES profiles (id) ON DELETE RESTRICT,
	CONSTRAINT uq_documents_storage_key UNIQUE (storage_key)
);

CREATE INDEX ix_documents_building_id ON documents (building_id);

CREATE INDEX ix_documents_lease_id ON documents (lease_id);

CREATE INDEX ix_documents_unit_id ON documents (unit_id);

CREATE INDEX ix_documents_owner_id ON documents (owner_id);

CREATE TABLE payment_allocations (
	id UUID DEFAULT gen_random_uuid() NOT NULL,
	owner_id UUID NOT NULL,
	receipt_id UUID NOT NULL,
	charge_id UUID NOT NULL,
	amount BIGINT NOT NULL,
	reversed_at TIMESTAMP WITH TIME ZONE,
	reversed_reason TEXT,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_payment_allocations PRIMARY KEY (id),
	CONSTRAINT fk_payment_allocations_receipt_id_owner_id FOREIGN KEY(receipt_id, owner_id) REFERENCES receipts (id, owner_id) ON DELETE CASCADE,
	CONSTRAINT fk_payment_allocations_charge_id_owner_id FOREIGN KEY(charge_id, owner_id) REFERENCES charges (id, owner_id) ON DELETE RESTRICT,
	CONSTRAINT ck_payment_allocations_amount_positive CHECK (amount > 0)
);

CREATE INDEX ix_payment_allocations_owner_id ON payment_allocations (owner_id);

CREATE INDEX ix_payment_allocations_receipt ON payment_allocations (receipt_id);

CREATE INDEX ix_payment_allocations_charge ON payment_allocations (charge_id);
"""


# updated_at 자동 갱신. ORM 을 거치지 않는 UPDATE 에서도 갱신되게 한다.
SET_UPDATED_AT_FN = """
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $fn$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$fn$
"""

# Supabase 가입 시 profiles 행을 자동 생성한다 (Supabase 공식 패턴).
# security definer + search_path='' + 완전 수식 이름은 공식 문서 그대로다.
# 이 트리거가 실패하면 회원가입 자체가 막히므로 ON CONFLICT 로 방어한다.
HANDLE_NEW_USER_FN = """
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER SET search_path = ''
AS $fn$
BEGIN
    INSERT INTO public.profiles (id, display_name)
    VALUES (new.id, new.raw_user_meta_data ->> 'display_name')
    ON CONFLICT (id) DO NOTHING;
    RETURN new;
END;
$fn$
"""


def _statements(sql: str) -> list[str]:
    """빈 줄로 구분된 DDL 덩어리를 개별 문장으로 나눈다.

    asyncpg 는 한 번에 여러 문장을 보내는 것을 싫어하므로 하나씩 실행한다.
    """
    return [chunk.strip().rstrip(";") for chunk in sql.split("\n\n") if chunk.strip()]


def upgrade() -> None:
    for statement in _statements(SCHEMA_SQL):
        op.execute(statement)

    op.execute(SET_UPDATED_AT_FN)
    for table in TABLES_WITH_UPDATED_AT:
        op.execute(
            f"CREATE TRIGGER trg_{table}_set_updated_at "
            f"BEFORE UPDATE ON public.{table} "
            f"FOR EACH ROW EXECUTE FUNCTION public.set_updated_at()"
        )

    op.execute(HANDLE_NEW_USER_FN)
    op.execute(
        "CREATE TRIGGER on_auth_user_created "
        "AFTER INSERT ON auth.users "
        "FOR EACH ROW EXECUTE FUNCTION public.handle_new_user()"
    )

    # FastAPI 가 유일한 게이트웨이이므로 Data API 로 직접 들어오는 경로를 닫는다.
    #
    # 주의: 백엔드는 bypassrls 권한이 있는 역할로 접속하므로 RLS 는 백엔드 쿼리를
    # 막아주지 않는다. RLS 의 실효는 anon/publishable 키로 Data API 를 때리는
    # 경로에 한정된다. 소유자 격리의 실제 방어선은 복합 외래키와 FastAPI 쪽 필터다.
    # RLS 를 켜는 이유는 Supabase 린터 0013(ERROR) 해소와 다층 방어다.
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE public.{table} FROM anon, authenticated")
        op.execute(f"GRANT ALL ON TABLE public.{table} TO service_role")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users")
    op.execute("DROP FUNCTION IF EXISTS public.handle_new_user()")

    for table in TABLES_WITH_UPDATED_AT:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_set_updated_at ON public.{table}")
    op.execute("DROP FUNCTION IF EXISTS public.set_updated_at()")

    for table in reversed(TABLES):
        op.execute(f"DROP TABLE IF EXISTS public.{table} CASCADE")

    for enum_type in ENUM_TYPES:
        op.execute(f"DROP TYPE IF EXISTS {enum_type}")
