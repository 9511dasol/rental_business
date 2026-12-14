"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { SLUG_BY_TYPE, TYPE_BY_SLUG } from "@/lib/nav";
import type { Building, BuildingType } from "@/lib/types";

/**
 * 상단 건물 네비게이션(기획서 §4.1 Building Navbar).
 *
 * 선택된 유형은 URL에서 끌어낸다.
 *   /properties/villa      -> 경로의 slug
 *   /buildings/<id>/...    -> 건물을 찾아 그 건물의 유형(§4.3)
 * 유형 맥락이 없는 화면(대시보드, 전체 수납 등)에서는 아무것도 그리지 않는다.
 */
export function BuildingNavbar({ buildings }: { buildings: Building[] }) {
  const pathname = usePathname();

  let activeType: BuildingType | null = null;
  let activeBuildingId: string | null = null;

  const propertyMatch = /^\/properties\/([^/]+)/.exec(pathname);
  const buildingMatch = /^\/buildings\/([^/]+)/.exec(pathname);

  if (propertyMatch) {
    activeType = TYPE_BY_SLUG[propertyMatch[1]] ?? null;
  } else if (buildingMatch) {
    activeBuildingId = buildingMatch[1];
    activeType = buildings.find((b) => b.id === activeBuildingId)?.type ?? null;
  }

  if (!activeType) return null;

  const list = buildings.filter((b) => b.type === activeType);
  const typeSlug = SLUG_BY_TYPE[activeType];

  return (
    // 건물이 많아지면 가로 스크롤로 넘긴다(§4.3).
    <nav className="flex items-center gap-1 overflow-x-auto">
      <Link
        href={`/properties/${typeSlug}`}
        className={cn(
          "shrink-0 rounded-md px-3 py-1.5 text-sm transition-colors",
          propertyMatch
            ? "bg-secondary text-secondary-foreground font-medium"
            : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
        )}
      >
        전체
      </Link>

      {list.map((building) => (
        <Link
          key={building.id}
          href={`/buildings/${building.id}`}
          className={cn(
            "shrink-0 rounded-md px-3 py-1.5 text-sm transition-colors",
            building.id === activeBuildingId
              ? "bg-secondary text-secondary-foreground font-medium"
              : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
          )}
        >
          {building.name}
        </Link>
      ))}

      <Button variant="ghost" size="sm" className="text-muted-foreground shrink-0" disabled>
        + 건물
      </Button>
    </nav>
  );
}
