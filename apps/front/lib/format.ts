import type {
  BuildingType,
  ChargeType,
  DateString,
  DepositEntryKind,
  LeaseType,
  MonthString,
  VatMode,
  Won,
} from "@/lib/types";

/** 600000 -> "600,000원" */
export function won(amount: Won): string {
  return `${amount.toLocaleString("ko-KR")}원`;
}

/** 600000 -> "600,000" (단위를 따로 붙일 때) */
export function wonPlain(amount: Won): string {
  return amount.toLocaleString("ko-KR");
}

/** 6000000 -> "600만", 125000000 -> "1억 2,500만". 카드의 요약 숫자용. */
export function wonShort(amount: Won): string {
  if (amount === 0) return "0원";
  const eok = Math.floor(amount / 100_000_000);
  const man = Math.floor((amount % 100_000_000) / 10_000);
  const parts: string[] = [];
  if (eok > 0) parts.push(`${eok.toLocaleString("ko-KR")}억`);
  if (man > 0) parts.push(`${man.toLocaleString("ko-KR")}만`);
  if (parts.length === 0) return won(amount);
  return `${parts.join(" ")}원`;
}

/** '2026-10-05' -> "10월 5일" */
export function monthDay(date: DateString): string {
  const [, m, d] = date.split("-");
  return `${Number(m)}월 ${Number(d)}일`;
}

/** '2026-10-05' -> "2026. 10. 5." */
export function fullDate(date: DateString): string {
  const [y, m, d] = date.split("-");
  return `${y}. ${Number(m)}. ${Number(d)}.`;
}

/** '2026-10' -> "2026년 10월" */
export function monthLabel(month: MonthString): string {
  const [y, m] = month.split("-");
  return `${y}년 ${Number(m)}월`;
}

/** 두 날짜 사이의 일수. 공실 기간 표시용. */
export function daysBetween(from: DateString, to: DateString): number {
  const ms = Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`);
  return Math.round(ms / 86_400_000);
}

/**
 * 받침 유무에 따라 조사를 붙인다.
 * "아파트이(가)" 같은 표기를 쓰지 않기 위한 것이다.
 *
 * 한글 음절 영역은 U+AC00~U+D7A3이고, (코드 - 0xAC00) % 28 === 0이면 받침이 없다.
 * 한글이 아닌 글자로 끝나면 받침 없는 쪽을 쓴다.
 */
function hasBatchim(word: string): boolean {
  const code = word.charCodeAt(word.length - 1);
  if (code < 0xac00 || code > 0xd7a3) return false;
  return (code - 0xac00) % 28 !== 0;
}

export const josa = {
  /** 아파트 -> "아파트가", 오피스텔 -> "오피스텔이" */
  iGa: (word: string) => word + (hasBatchim(word) ? "이" : "가"),
  /** 아파트 -> "아파트를", 오피스텔 -> "오피스텔을" */
  eulReul: (word: string) => word + (hasBatchim(word) ? "을" : "를"),
  /** 아파트 -> "아파트는", 오피스텔 -> "오피스텔은" */
  eunNeun: (word: string) => word + (hasBatchim(word) ? "은" : "는"),
};

export const BUILDING_TYPE_LABEL: Record<BuildingType, string> = {
  VILLA: "빌라",
  OFFICETEL: "오피스텔",
  COMMERCIAL: "상가",
  APARTMENT: "아파트",
};

/**
 * 유형에 따라 호실을 부르는 말이 다르다(기획서 §4.3).
 * 데이터 모델의 이름은 Unit 하나로 통일하고 표기만 바꾼다.
 */
export const UNIT_NOUN: Record<BuildingType, string> = {
  VILLA: "세대",
  OFFICETEL: "호실",
  COMMERCIAL: "점포",
  APARTMENT: "세대",
};

export const CHARGE_TYPE_LABEL: Record<ChargeType, string> = {
  RENT: "월세",
  MAINTENANCE: "관리비",
};

export const LEASE_TYPE_LABEL: Record<LeaseType, string> = {
  MONTHLY: "월세",
  JEONSE: "전세",
};

export const VAT_MODE_LABEL: Record<VatMode, string> = {
  NONE: "부가세 없음",
  EXCLUSIVE: "부가세 별도",
  INCLUSIVE: "부가세 포함",
};

/** 기획서 §3.1.6 의 보증금 기록 종류. */
export const DEPOSIT_KIND_LABEL: Record<DepositEntryKind, string> = {
  PRIOR: "등록 전에 받은 보증금",
  DOWN_PAYMENT: "계약금",
  INTERIM: "중도금",
  BALANCE: "잔금",
  INCREASE: "증액분",
  DECREASE_REFUND: "감액분 반환",
  FINAL_REFUND: "만기 반환",
  TRANSFER_IN: "이전 계약에서 넘겨받음",
  TRANSFER_OUT: "새 계약으로 넘김",
  OTHER: "기타",
};

/** '1234567891' -> "123-45-67891" */
export function businessRegNo(digits: string): string {
  return `${digits.slice(0, 3)}-${digits.slice(3, 5)}-${digits.slice(5)}`;
}
