/** 사이드바와 건물 탭 정의. 기획서 §4.1~4.2, §7.1의 URL과 대응한다. */

import type { BuildingType } from "@/lib/types";

export interface PropertyTypeNav {
  type: BuildingType;
  /** /properties/[type] 의 경로 값 */
  slug: string;
  label: string;
}

export const PROPERTY_TYPES: PropertyTypeNav[] = [
  { type: "VILLA", slug: "villa", label: "빌라" },
  { type: "OFFICETEL", slug: "officetel", label: "오피스텔" },
  { type: "COMMERCIAL", slug: "commercial", label: "상가" },
  { type: "APARTMENT", slug: "apartment", label: "아파트" },
];

export const TYPE_BY_SLUG: Record<string, BuildingType> = Object.fromEntries(
  PROPERTY_TYPES.map((t) => [t.slug, t.type]),
);

export const SLUG_BY_TYPE: Record<BuildingType, string> = Object.fromEntries(
  PROPERTY_TYPES.map((t) => [t.type, t.slug]),
) as Record<BuildingType, string>;

/** 모든 건물을 가로지르는 집계 화면(§4.2 '관리'). */
export const MANAGE_NAV = [
  { href: "/payments", label: "전체 수납" },
  { href: "/contracts", label: "전체 계약" },
  { href: "/contracts/expiring", label: "계약 만기" },
  { href: "/calendar", label: "전체 일정" },
  { href: "/maintenance", label: "유지보수" },
] as const;

export const SYSTEM_NAV = [
  { href: "/notifications", label: "알림" },
  { href: "/settings", label: "설정" },
] as const;

/**
 * 건물 내부 기능 탭(§4.1 Content Header).
 * segment가 빈 문자열이면 건물 요약 페이지다.
 */
export const BUILDING_TABS = [
  { segment: "", label: "요약" },
  { segment: "units", label: null }, // 유형에 따라 세대/호실/점포로 바뀐다(§4.3)
  { segment: "contracts", label: "계약" },
  { segment: "payments", label: "수납" },
  { segment: "maintenance", label: "유지보수" },
  { segment: "documents", label: "문서" },
] as const;
