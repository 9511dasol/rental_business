/**
 * 화면 골격 검증용 더미 데이터. 실제 운영 데이터가 아니다.
 * §9 6번 단계에서 화면이 API에 붙으면 이 파일은 삭제한다.
 *
 * 2026-10 기준으로 §3.1.3의 네 가지 상태가 전부 나오도록 구성했다.
 *   101호 완료 / 102호 부분 납부+연체 / 201호 연체 / 202호 예정 / 301호 공실
 * 노원오피스텔 201호는 월 중간 입주라 일할 청구가 걸린다(§3.1.2).
 */

import type {
  Building,
  Lease,
  Maintenance,
  PaymentAllocation,
  Receipt,
  Tenant,
  Unit,
} from "@/lib/types";

/** 더미 데이터의 '오늘'. 실제 날짜를 쓰면 연체/예정 상태가 날마다 바뀐다. */
export const TODAY = "2026-10-12";
export const CURRENT_MONTH = "2026-10";

export const buildings: Building[] = [
  {
    id: "bld-dobong",
    type: "VILLA",
    name: "도봉빌라",
    address: "서울 도봉구 도봉로 123",
    built_year: 2015,
    parking_count: 5,
    memo: null,
  },
  {
    id: "bld-ssangmun",
    type: "VILLA",
    name: "쌍문빌라",
    address: "서울 도봉구 쌍문로 45",
    built_year: 2009,
    parking_count: 3,
    memo: null,
  },
  {
    id: "bld-changdong",
    type: "VILLA",
    name: "창동빌라",
    address: "서울 도봉구 창동로 77",
    built_year: 2018,
    parking_count: 4,
    memo: "옥상 방수 2024년 시공",
  },
  {
    id: "bld-nowon",
    type: "OFFICETEL",
    name: "노원오피스텔",
    address: "서울 노원구 노해로 200",
    built_year: 2020,
    parking_count: 20,
    memo: null,
  },
  {
    id: "bld-suyu",
    type: "COMMERCIAL",
    name: "수유상가",
    address: "서울 강북구 도봉로 88",
    built_year: 2005,
    parking_count: 8,
    memo: null,
  },
  // 아파트는 일부러 비워 두었다. 등록 건물이 없을 때의 화면(§4.3)을 확인하기 위함이다.
];

export const units: Unit[] = [
  // --- 도봉빌라 ---
  u("unit-db-101", "bld-dobong", "101", 1, 42.9),
  u("unit-db-102", "bld-dobong", "102", 1, 42.9),
  u("unit-db-201", "bld-dobong", "201", 2, 48.5),
  u("unit-db-202", "bld-dobong", "202", 2, 48.5),
  {
    ...u("unit-db-301", "bld-dobong", "301", 3, 52.1),
    vacancy_started_at: "2026-08-21",
    asking_deposit: 20_000_000,
    asking_rent: 700_000,
    asking_maintenance_fee: 70_000,
  },
  // --- 쌍문빌라 ---
  u("unit-sm-101", "bld-ssangmun", "101", 1, 39.6),
  u("unit-sm-102", "bld-ssangmun", "102", 1, 39.6),
  {
    ...u("unit-sm-201", "bld-ssangmun", "201", 2, 44.2),
    vacancy_started_at: "2026-09-30",
    asking_deposit: 15_000_000,
    asking_rent: 600_000,
    asking_maintenance_fee: 50_000,
  },
  // --- 창동빌라 ---
  u("unit-cd-101", "bld-changdong", "101", 1, 46.0),
  u("unit-cd-201", "bld-changdong", "201", 2, 46.0),
  // --- 노원오피스텔 ---
  u("unit-nw-101", "bld-nowon", "101", 1, 23.1),
  u("unit-nw-201", "bld-nowon", "201", 2, 23.1),
  // --- 수유상가 ---
  u("unit-su-101", "bld-suyu", "101", 1, 66.0),
  u("unit-su-102", "bld-suyu", "102", 1, 58.3),
];

export const tenants: Tenant[] = [
  t("ten-kim", "김민수", "010-2345-6789"),
  t("ten-lee", "이서연", "010-3456-7890"),
  t("ten-park", "박지훈", "010-4567-8901"),
  t("ten-choi", "최유진", "010-5678-9012"),
  t("ten-jung", "정다은", "010-6789-0123"),
  t("ten-kang", "강태호", "010-7890-1234"),
  t("ten-yoon", "윤하늘", "010-8901-2345"),
  t("ten-shin", "신예은", "010-9012-3456"),
  t("ten-oh", "오준서", "010-0123-4567"),
  t("ten-seo", "서민재", "010-1234-5678"),
  t("ten-han", "한소희", "010-2345-6780"),
];

export const leases: Lease[] = [
  // 도봉빌라 101: 완료 (납기 5일, 전액 납부)
  l("lease-db-101", "unit-db-101", "ten-kim", 20_000_000, 650_000, 60_000, "2025-03-05", "2027-03-04", 5),
  // 도봉빌라 102: 부분 납부 + 연체 (납기 10일, 60만 중 30만) — 기획서 §5.5 예시
  l("lease-db-102", "unit-db-102", "ten-lee", 20_000_000, 600_000, 60_000, "2025-06-10", "2027-06-09", 10),
  // 도봉빌라 201: 연체 (납기 1일, 미납)
  l("lease-db-201", "unit-db-201", "ten-park", 25_000_000, 720_000, 70_000, "2024-11-01", "2026-10-31", 1),
  // 도봉빌라 202: 예정 (납기 25일, 아직 안 지남)
  l("lease-db-202", "unit-db-202", "ten-choi", 25_000_000, 700_000, 70_000, "2025-09-25", "2027-09-24", 25),

  l("lease-sm-101", "unit-sm-101", "ten-jung", 15_000_000, 580_000, 50_000, "2025-01-15", "2026-11-14", 15),
  l("lease-sm-102", "unit-sm-102", "ten-kang", 15_000_000, 600_000, 50_000, "2025-04-20", "2027-04-19", 20),

  l("lease-cd-101", "unit-cd-101", "ten-yoon", 22_000_000, 680_000, 60_000, "2025-07-05", "2027-07-04", 5),
  l("lease-cd-201", "unit-cd-201", "ten-shin", 22_000_000, 680_000, 60_000, "2025-02-10", "2026-12-09", 10),

  l("lease-nw-101", "unit-nw-101", "ten-oh", 10_000_000, 750_000, 100_000, "2025-05-01", "2027-04-30", 1),
  // 월 중간 입주 -> 2026-10 청구가 일할 계산된다(§3.1.2).
  l("lease-nw-201", "unit-nw-201", "ten-seo", 10_000_000, 800_000, 100_000, "2026-10-16", "2028-10-15", 16),

  l("lease-su-101", "unit-su-101", "ten-han", 50_000_000, 1_800_000, 150_000, "2024-03-01", "2027-02-28", 1),
  // 수유상가 102는 공실 처리 없이 계약만 종료된 상태로 둔다(과거 계약 표시 확인용).
];

export const receipts: Receipt[] = [
  r("rcp-db-101", "2026-10-05T09:12:00+09:00", 710_000, "김민수"),
  r("rcp-db-102", "2026-10-09T14:03:00+09:00", 300_000, "이서연"),
  r("rcp-sm-101", "2026-10-15T10:21:00+09:00", 630_000, "정다은"),
  r("rcp-cd-101", "2026-10-05T08:44:00+09:00", 740_000, "윤하늘"),
  r("rcp-nw-101", "2026-10-01T11:30:00+09:00", 850_000, "오준서"),
  r("rcp-su-101", "2026-10-01T09:05:00+09:00", 1_950_000, "한소희"),
];

/**
 * 청구 id는 `{leaseId}:{month}:{type}` 규칙으로 생성된다(mock/billing.ts).
 * 한 번의 입금이 월세와 관리비로 나뉘어 배분되는 모습을 보여준다(§5.5).
 */
export const allocations: PaymentAllocation[] = [
  a("alc-1", "rcp-db-101", "lease-db-101:2026-10:RENT", 650_000),
  a("alc-2", "rcp-db-101", "lease-db-101:2026-10:MAINTENANCE", 60_000),

  // 60만 청구에 30만만 들어왔다. 완료로 처리하지 않는다.
  a("alc-3", "rcp-db-102", "lease-db-102:2026-10:RENT", 300_000),

  a("alc-4", "rcp-sm-101", "lease-sm-101:2026-10:RENT", 580_000),
  a("alc-5", "rcp-sm-101", "lease-sm-101:2026-10:MAINTENANCE", 50_000),

  a("alc-6", "rcp-cd-101", "lease-cd-101:2026-10:RENT", 680_000),
  a("alc-7", "rcp-cd-101", "lease-cd-101:2026-10:MAINTENANCE", 60_000),

  a("alc-8", "rcp-nw-101", "lease-nw-101:2026-10:RENT", 750_000),
  a("alc-9", "rcp-nw-101", "lease-nw-101:2026-10:MAINTENANCE", 100_000),

  a("alc-10", "rcp-su-101", "lease-su-101:2026-10:RENT", 1_800_000),
  a("alc-11", "rcp-su-101", "lease-su-101:2026-10:MAINTENANCE", 150_000),
];

export const maintenances: Maintenance[] = [
  {
    id: "mnt-1",
    building_id: "bld-dobong",
    unit_id: "unit-db-201",
    title: "보일러 온수 불량",
    status: "IN_PROGRESS",
    vendor: "도봉설비",
    estimated_cost: 250_000,
    actual_cost: null,
    opened_at: "2026-10-08",
    completed_at: null,
  },
  {
    id: "mnt-2",
    building_id: "bld-dobong",
    unit_id: null,
    title: "계단 센서등 교체",
    status: "OPEN",
    vendor: null,
    estimated_cost: 80_000,
    actual_cost: null,
    opened_at: "2026-10-11",
    completed_at: null,
  },
  {
    id: "mnt-3",
    building_id: "bld-ssangmun",
    unit_id: "unit-sm-102",
    title: "싱크대 배수 누수",
    status: "COMPLETED",
    vendor: "쌍문수도",
    estimated_cost: 120_000,
    actual_cost: 150_000,
    opened_at: "2026-09-22",
    completed_at: "2026-09-25",
  },
  {
    id: "mnt-4",
    building_id: "bld-nowon",
    unit_id: null,
    title: "엘리베이터 정기 점검",
    status: "OPEN",
    vendor: "한국승강기",
    estimated_cost: 300_000,
    actual_cost: null,
    opened_at: "2026-10-10",
    completed_at: null,
  },
];

// --- 생성 헬퍼 (반복되는 null 필드를 줄이기 위한 것뿐이다) ---

function u(
  id: string,
  building_id: string,
  label: string,
  floor: number,
  area_m2: number,
): Unit {
  return {
    id,
    building_id,
    label,
    floor,
    area_m2,
    memo: null,
    vacancy_started_at: null,
    asking_deposit: null,
    asking_rent: null,
    asking_maintenance_fee: null,
  };
}

function t(id: string, name: string, phone: string): Tenant {
  return { id, name, phone, memo: null };
}

function l(
  id: string,
  unit_id: string,
  tenant_id: string,
  deposit: number,
  monthly_rent: number,
  maintenance_fee: number,
  start_date: string,
  end_date: string,
  payment_day: number,
): Lease {
  return {
    id,
    unit_id,
    tenant_id,
    deposit,
    monthly_rent,
    maintenance_fee,
    start_date,
    end_date,
    payment_day,
    status: "ACTIVE",
    previous_lease_id: null,
  };
}

function r(id: string, received_at: string, amount: number, payer_name: string): Receipt {
  return { id, received_at, amount, method: "BANK_TRANSFER", payer_name, voided_at: null };
}

function a(id: string, receipt_id: string, charge_id: string, amount: number): PaymentAllocation {
  return { id, receipt_id, charge_id, amount, reversed_at: null };
}
