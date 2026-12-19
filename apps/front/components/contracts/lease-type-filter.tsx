import Link from "next/link";

import { Button } from "@/components/ui/button";
import { LEASE_TYPE_LABEL } from "@/lib/format";
import type { LeaseType } from "@/lib/types";

/**
 * 월세·전세 필터(§5.3). 상태를 URL(?type=)에 두어 새로고침·공유해도 그대로 보인다(§4.3).
 * 값이 없거나 모르는 값이면 전체다.
 */

const OPTIONS: { value: LeaseType | null; label: string }[] = [
  { value: null, label: "전체" },
  { value: "MONTHLY", label: LEASE_TYPE_LABEL.MONTHLY },
  { value: "JEONSE", label: LEASE_TYPE_LABEL.JEONSE },
];

/** searchParams 의 type 값을 계약 유형으로 읽는다. */
export function parseLeaseType(value: string | string[] | undefined): LeaseType | null {
  const raw = Array.isArray(value) ? value[0] : value;
  return raw === "MONTHLY" || raw === "JEONSE" ? raw : null;
}

export function LeaseTypeFilter({
  basePath,
  current,
}: {
  basePath: string;
  current: LeaseType | null;
}) {
  return (
    <div className="flex gap-1" role="group" aria-label="계약 유형">
      {OPTIONS.map((option) => (
        <Button
          key={option.label}
          asChild
          size="sm"
          variant={option.value === current ? "secondary" : "ghost"}
        >
          <Link
            href={option.value ? `${basePath}?type=${option.value}` : basePath}
            aria-current={option.value === current ? "true" : undefined}
          >
            {option.label}
          </Link>
        </Button>
      ))}
    </div>
  );
}
