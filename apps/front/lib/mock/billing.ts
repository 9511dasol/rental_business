/**
 * 기획서 §3.1 업무 규칙의 **임시** 구현.
 *
 * 경고: 금액 규칙의 진짜 구현 위치는 백엔드다(결정 D-016). 이 파일은 API가
 * 생기기 전에 화면을 눌러볼 수 있게 하려고 둔 것이며, §9 6번 단계에서 삭제한다.
 * 규칙을 바꿀 일이 생기면 여기가 아니라 기획서 §3.1과 백엔드를 먼저 고친다.
 */

import type { Charge, DateString, Lease, MonthString, PaymentAllocation, Won } from "@/lib/types";

/** '2026-10' -> 31 */
export function daysInMonth(month: MonthString): number {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

function lastDayOf(month: MonthString): DateString {
  return `${month}-${String(daysInMonth(month)).padStart(2, "0")}`;
}

/**
 * 납기일. 해당 월에 없는 날짜는 말일로 보정한다(§3.1.2).
 * payment_day=31, 2026-02 -> '2026-02-28'
 */
export function dueDate(month: MonthString, paymentDay: number): DateString {
  const day = Math.min(paymentDay, daysInMonth(month));
  return `${month}-${String(day).padStart(2, "0")}`;
}

/** 일할 계산. 원 단위 절사(§3.1.2). */
export function prorate(monthlyAmount: Won, days: number, totalDays: number): Won {
  return Math.floor((monthlyAmount * days) / totalDays);
}

function inclusiveDays(from: DateString, to: DateString): number {
  const ms = Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`);
  return Math.round(ms / 86_400_000) + 1;
}

/**
 * 한 계약의 특정 월 청구를 만든다(§3.1.1).
 * 월세와 관리비를 각각 1건으로 분리하며, 합산하지 않는다.
 */
export function generateCharges(lease: Lease, month: MonthString): Charge[] {
  if (lease.status !== "ACTIVE") return [];

  const monthStart = `${month}-01`;
  const monthEnd = lastDayOf(month);

  // 계약 기간이 이 달에 하루라도 걸쳐야 청구가 생긴다.
  const from = lease.start_date > monthStart ? lease.start_date : monthStart;
  const to = lease.end_date < monthEnd ? lease.end_date : monthEnd;
  if (from > to) return [];

  const total = daysInMonth(month);
  const days = inclusiveDays(from, to);
  // 중간 월은 일할하지 않고 전액 청구한다.
  const isProrated = days < total;
  const due = dueDate(month, lease.payment_day);

  const build = (type: "RENT" | "MAINTENANCE", monthly: Won): Charge => ({
    id: `${lease.id}:${month}:${type}`,
    lease_id: lease.id,
    billing_month: month,
    type,
    amount: isProrated ? prorate(monthly, days, total) : monthly,
    due_date: due,
    is_prorated: isProrated,
    canceled_at: null,
  });

  const charges = [build("RENT", lease.monthly_rent)];
  if (lease.maintenance_fee > 0) charges.push(build("MAINTENANCE", lease.maintenance_fee));
  return charges;
}

export type ChargeState = "SCHEDULED" | "PARTIAL" | "PAID" | "CANCELED";

export interface ChargeStatus {
  allocated: Won;
  balance: Won;
  state: ChargeState;
  /** 납기 익일부터 true. 금액 집계용이며 알림 유예 3일과는 별개다(§3.1.3). */
  overdue: boolean;
}

/**
 * 청구 상태를 산출한다. 저장된 컬럼이 아니라 파생값이다(결정 D-019).
 * 취소된 배분(reversed_at)은 합계에서 빠지므로 잔액이 즉시 복구된다.
 */
export function chargeStatus(
  charge: Charge,
  allocations: PaymentAllocation[],
  today: DateString,
): ChargeStatus {
  const allocated = allocations
    .filter((a) => a.charge_id === charge.id && a.reversed_at === null)
    .reduce((sum, a) => sum + a.amount, 0);

  const balance = charge.amount - allocated;
  const overdue = balance > 0 && today > charge.due_date;

  if (charge.canceled_at) return { allocated, balance, state: "CANCELED", overdue: false };
  if (balance <= 0) return { allocated, balance: 0, state: "PAID", overdue: false };
  if (allocated > 0) return { allocated, balance, state: "PARTIAL", overdue };
  return { allocated, balance, state: "SCHEDULED", overdue };
}

/** §3.1.3 표의 표시 문구. '부분 납부 + 연체'가 한 칸에 들어가야 한다. */
export function chargeStatusLabel(status: ChargeStatus): string {
  switch (status.state) {
    case "CANCELED":
      return "취소";
    case "PAID":
      return "완료";
    case "PARTIAL":
      return status.overdue ? "부분 납부 · 연체" : "부분 납부";
    case "SCHEDULED":
      return status.overdue ? "연체" : "예정";
  }
}

export function chargeStatusTone(
  status: ChargeStatus,
): "paid" | "overdue" | "partial" | "scheduled" | "canceled" {
  if (status.state === "CANCELED") return "canceled";
  if (status.state === "PAID") return "paid";
  if (status.overdue) return "overdue";
  if (status.state === "PARTIAL") return "partial";
  return "scheduled";
}
