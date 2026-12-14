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
  status: LeaseStatus;
  previous_lease_id: string | null;
}

export interface Charge {
  id: string;
  lease_id: string;
  billing_month: MonthString;
  type: ChargeType;
  amount: Won;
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
