import { Badge } from "@/components/ui/badge";
import { LEASE_TYPE_LABEL, VAT_MODE_LABEL, won, wonPlain } from "@/lib/format";
import type { Lease, LeaseType, VatMode } from "@/lib/types";

/**
 * 계약 조건을 표와 상세에서 같은 모양으로 보여 주는 조각들(§5.3, §5.4).
 * 전세는 건물 유형이 아니라 계약의 속성이라 호실·계약 목록에서 이 배지로 구분한다(§4.3).
 */

export function LeaseTypeBadge({ type }: { type: LeaseType }) {
  if (type === "MONTHLY") {
    return <span className="text-muted-foreground text-xs">{LEASE_TYPE_LABEL.MONTHLY}</span>;
  }
  return (
    <Badge
      variant="outline"
      className="border-sky-600/30 bg-sky-600/10 font-normal text-sky-700 dark:text-sky-400"
    >
      {LEASE_TYPE_LABEL.JEONSE}
    </Badge>
  );
}

/** 부가세 설정이 '없음'이면 아무것도 그리지 않는다. 주택 계약 대부분이 그렇다. */
export function VatTag({ mode }: { mode: VatMode }) {
  if (mode === "NONE") return null;
  return <span className="text-muted-foreground ml-1 text-[11px]">{VAT_MODE_LABEL[mode]}</span>;
}

/**
 * 계약의 월세 칸. 전세는 0 대신 '전세'로 적는다(§5.3).
 * full 이면 단위(원)를 붙인다(상세 화면용).
 */
export function RentTerm({ lease, full }: { lease: Lease; full?: boolean }) {
  if (lease.lease_type === "JEONSE") {
    return <span className="text-muted-foreground">{LEASE_TYPE_LABEL.JEONSE}</span>;
  }
  return (
    <>
      {full ? won(lease.monthly_rent) : wonPlain(lease.monthly_rent)}
      <VatTag mode={lease.rent_vat_mode} />
    </>
  );
}

export function MaintenanceTerm({ lease, full }: { lease: Lease; full?: boolean }) {
  return (
    <>
      {full ? won(lease.maintenance_fee) : wonPlain(lease.maintenance_fee)}
      {lease.maintenance_fee > 0 && <VatTag mode={lease.maintenance_vat_mode} />}
    </>
  );
}
