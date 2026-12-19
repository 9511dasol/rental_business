/**
 * 보증금 기록과 계약 만기 규칙(§3.1.6)의 **임시** 구현.
 *
 * mock/billing.ts 와 같은 처지다. 진짜 구현은 백엔드 services/deposits.py,
 * services/leases.py(expiry_status)이고, 화면이 API에 붙으면 이 파일은 삭제한다.
 */

import { daysBetween } from "@/lib/format";
import type {
  DateString,
  DepositEntry,
  DepositSummary,
  Lease,
  LeaseStatus,
  Won,
} from "@/lib/types";

/** 계약 한 건의 보증금 현황. 취소한 기록은 합계에서 뺀다. 실제 날짜가 없으면 예정이다. */
export function depositSummary(lease: Lease, entries: DepositEntry[]): DepositSummary {
  const own = entries.filter((e) => e.lease_id === lease.id);
  const live = own.filter((e) => e.canceled_at === null);

  const sum = (direction: "IN" | "OUT", done: boolean): Won =>
    live
      .filter((e) => e.direction === direction && (e.occurred_on !== null) === done)
      .reduce((total, e) => total + e.amount, 0);

  const received = sum("IN", true);
  const returned = sum("OUT", true);
  const held = received - returned;

  return {
    lease_id: lease.id,
    deposit: lease.deposit,
    held,
    received,
    returned,
    planned_in: sum("IN", false),
    planned_out: sum("OUT", false),
    mismatch: held !== lease.deposit,
    entries: [...own].sort(byEntryDate),
  };
}

/**
 * 백엔드 deposit_summary 의 정렬과 같다: 실제 날짜 순(예정 기록은 모두 뒤로), 그다음 예정일 순
 * (없으면 뒤로), 그다음 넣은 순서. Array.sort 는 안정 정렬이라 마지막 기준은 따로 쓰지 않는다.
 */
function byEntryDate(a: DepositEntry, b: DepositEntry): number {
  return nullsLast(a.occurred_on, b.occurred_on) || nullsLast(a.due_date, b.due_date);
}

function nullsLast(a: DateString | null, b: DateString | null): number {
  if (a === b) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  return a.localeCompare(b);
}

export interface ExpiryStatus {
  /** 오늘부터 만기일까지. 지났으면 음수 */
  daysLeft: number;
  /** 끝났는데 돌려줄 보증금이 남았다 */
  outstanding: boolean;
  /** 만기 목록에 넣는다 */
  listed: boolean;
}

/**
 * 진행 중이고 만기가 withinDays 안에 있거나 이미 지난 계약. 대시보드·건물 요약의
 * '만료 예정'과 만기 목록이 모두 이 기준 하나를 쓴다.
 */
export function isExpiringSoon(
  status: LeaseStatus,
  endDate: DateString,
  today: DateString,
  withinDays: number,
): boolean {
  return status === "ACTIVE" && daysBetween(today, endDate) <= withinDays;
}

/**
 * 만기 목록에 넣을지 정한다.
 *   - 진행 중이고 만기가 withinDays 안에 있거나 이미 지난 계약(isExpiringSoon)
 *   - 끝났거나(ENDED·CANCELLED) 만기가 지났는데 보유 보증금이 남은 계약
 */
export function expiryStatus(
  status: LeaseStatus,
  endDate: DateString,
  held: Won,
  today: DateString,
  withinDays: number,
): ExpiryStatus {
  const daysLeft = daysBetween(today, endDate);
  const finished = status === "ENDED" || status === "CANCELLED" || daysLeft < 0;
  const outstanding = finished && held > 0;
  const upcoming = isExpiringSoon(status, endDate, today, withinDays);
  return { daysLeft, outstanding, listed: upcoming || outstanding };
}
