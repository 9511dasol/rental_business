/**
 * API 응답 타입. 백엔드(apps/back)의 SQLAlchemy 모델과 1:1로 대응한다.
 *
 * 필드명이 snake_case인 것은 의도적이다. FastAPI/Pydantic이 기본적으로
 * snake_case로 직렬화하므로, 중간에 변환 계층을 두지 않고 그대로 받는다.
 * 변환 계층은 필드가 늘어날 때마다 조용히 어긋나는 버그의 원천이 된다.
 */

export type BuildingType = "VILLA" | "OFFICETEL" | "COMMERCIAL" | "APARTMENT";
export type LeaseStatus = "DRAFT" | "ACTIVE" | "ENDED" | "CANCELLED";
export type ChargeType = "RENT" | "MAINTENANCE";
export type ReceiptMethod = "BANK_TRANSFER" | "CASH" | "CARD" | "OTHER";
export type MaintenanceStatus = "OPEN" | "IN_PROGRESS" | "COMPLETED";
/** 반전세(보증부 월세)는 MONTHLY 다. 전세는 월세가 0원이고 관리비만 청구한다(§3.1.6). */
export type LeaseType = "MONTHLY" | "JEONSE";
/** 부가세 설정(§3.1.5). 없음 / 별도(계약 금액이 공급가) / 포함(계약 금액이 합계). */
export type VatMode = "NONE" | "EXCLUSIVE" | "INCLUSIVE";
export type DepositDirection = "IN" | "OUT";
export type DepositEntryKind =
  | "PRIOR"
  | "DOWN_PAYMENT"
  | "INTERIM"
  | "BALANCE"
  | "INCREASE"
  | "DECREASE_REFUND"
  | "FINAL_REFUND"
  | "TRANSFER_IN"
  | "TRANSFER_OUT"
  | "OTHER";

/** 금액은 전부 정수 원 단위다. 소수점이 등장하면 버그다. */
export type Won = number;

/** 'YYYY-MM-DD' */
export type DateString = string;
/** 'YYYY-MM' */
export type MonthString = string;

export interface Building {
  id: string;
  type: BuildingType;
  name: string;
  address: string;
  built_year: number | null;
  parking_count: number | null;
  memo: string | null;
}

export interface Unit {
  id: string;
  building_id: string;
  label: string;
  floor: number | null;
  area_m2: number | null;
  memo: string | null;
  /** 공실일 때만 채워진다. 직전 계약 종료일과 다를 수 있다. */
  vacancy_started_at: DateString | null;
  asking_deposit: Won | null;
  asking_rent: Won | null;
  asking_maintenance_fee: Won | null;
}

export interface Tenant {
  id: string;
  name: string;
  phone: string | null;
  memo: string | null;
  /** 상가 임차인(사업자)의 상호. 세금계산서 발행 대상 목록에 쓴다(§3.1.5). */
  business_name: string | null;
  /** 숫자 10자리. 주민번호는 받지 않는다. */
  business_reg_no: string | null;
}

export interface Lease {
  id: string;
  unit_id: string;
  tenant_id: string;
  deposit: Won;
  monthly_rent: Won;
  maintenance_fee: Won;
  start_date: DateString;
  end_date: DateString;
  /** 1~31. 해당 월에 없는 날짜는 말일로 보정한다(기획서 §3.1.2). */
  payment_day: number;
  lease_type: LeaseType;
  rent_vat_mode: VatMode;
  maintenance_vat_mode: VatMode;
  status: LeaseStatus;
  previous_lease_id: string | null;
}

export interface Charge {
  id: string;
  lease_id: string;
  billing_month: MonthString;
  type: ChargeType;
  /** 부가세 포함 합계. 잔액·배분·매칭은 모두 이 금액 기준이다(§3.1.5). */
  amount: Won;
  supply_amount: Won;
  vat_amount: Won;
  /** 청구를 만들 때의 부가세 방식. 금액을 고치면 이 방식으로 부가세를 다시 나눈다. */
  vat_mode: VatMode;
  due_date: DateString;
  /** 첫 달·마지막 달 일할 계산 여부(§3.1.2). 금액이 계약액과 달라도 오류가 아님을 뜻한다. */
  is_prorated: boolean;
  canceled_at: string | null;
}

export interface Receipt {
  id: string;
  received_at: string;
  amount: Won;
  method: ReceiptMethod;
  payer_name: string | null;
  voided_at: string | null;
}

export interface PaymentAllocation {
  id: string;
  receipt_id: string;
  charge_id: string;
  amount: Won;
  /** 취소된 배분. 잔액 계산에서 제외하되 이력은 남는다(§3.1.3). */
  reversed_at: string | null;
}

export interface Maintenance {
  id: string;
  building_id: string;
  unit_id: string | null;
  title: string;
  status: MaintenanceStatus;
  vendor: string | null;
  estimated_cost: Won | null;
  actual_cost: Won | null;
  opened_at: DateString;
  completed_at: DateString | null;
}

/**
 * 보증금 기록(§3.1.6). 앱은 보증금을 받거나 돌려주지 않고 기록만 한다.
 * 지우지 않고 canceled_at 으로 취소한다. occurred_on 이 없으면 예정 기록이다.
 */
export interface DepositEntry {
  id: string;
  lease_id: string;
  /** 갱신 때 자동으로 만든 넘김·넘겨받음 짝 */
  counterpart_id: string | null;
  kind: DepositEntryKind;
  direction: DepositDirection;
  amount: Won;
  due_date: DateString | null;
  occurred_on: DateString | null;
  memo: string | null;
  canceled_at: string | null;
  canceled_reason: string | null;
}

/** GET /leases/{id}/deposit 의 응답. 합계는 취소하지 않은 기록만 센다. */
export interface DepositSummary {
  lease_id: string;
  /** 계약에 적은 보증금 */
  deposit: Won;
  /** 실제로 받은 합계 - 돌려준 합계 */
  held: Won;
  received: Won;
  returned: Won;
  planned_in: Won;
  planned_out: Won;
  /** 계약 보증금과 보유 보증금이 다르다 */
  mismatch: boolean;
  entries: DepositEntry[];
}

/** GET /leases/expiring 의 한 줄(§3.1.6). */
export interface ExpiringLease {
  lease_id: string;
  lease_type: LeaseType;
  status: LeaseStatus;
  end_date: DateString;
  /** 오늘부터 만기일까지. 지났으면 음수 */
  days_left: number;
  deposit: Won;
  held_deposit: Won;
  deposit_mismatch: boolean;
  /** 끝났거나 만기가 지났는데 돌려줄 보증금이 남았다 */
  deposit_outstanding: boolean;
  unit_id: string;
  unit_label: string;
  building_id: string;
  building_name: string;
  tenant_id: string;
  tenant_name: string;
}
