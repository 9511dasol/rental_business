"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";
import { BUILDING_TABS } from "@/lib/nav";
import { UNIT_NOUN } from "@/lib/format";
import type { BuildingType } from "@/lib/types";

/**
 * 건물 내부 기능 탭(기획서 §4.1 Content Header).
 * 호실을 부르는 말은 유형에 따라 달라진다(§4.3) — 데이터는 Unit 하나지만 표기만 바꾼다.
 */
export function BuildingTabs({
  buildingId,
  buildingType,
}: {
  buildingId: string;
  buildingType: BuildingType;
}) {
  const pathname = usePathname();
  const base = `/buildings/${buildingId}`;

  return (
    <div className="border-border -mb-px flex gap-1 overflow-x-auto border-b">
      {BUILDING_TABS.map((tab) => {
        const href = tab.segment ? `${base}/${tab.segment}` : base;
        const active = tab.segment
          ? pathname.startsWith(`${base}/${tab.segment}`)
          : pathname === base;

        return (
          <Link
            key={tab.segment || "summary"}
            href={href}
            className={cn(
              "shrink-0 border-b-2 px-3 py-2 text-sm transition-colors",
              active
                ? "border-primary text-foreground font-medium"
                : "text-muted-foreground hover:text-foreground border-transparent",
            )}
          >
            {tab.label ?? UNIT_NOUN[buildingType]}
          </Link>
        );
      })}
    </div>
  );
}
