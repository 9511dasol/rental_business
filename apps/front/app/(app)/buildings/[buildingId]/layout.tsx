import { notFound } from "next/navigation";

import { BuildingTabs } from "@/components/layout/building-tabs";
import { BUILDING_TYPE_LABEL } from "@/lib/format";
import { getBuilding } from "@/lib/mock/api";

/**
 * 건물 콘텐츠 헤더(기획서 §4.1).
 * 건물명·주소와 2차 기능 탭을 유지하고, 그 아래만 페이지별로 바뀐다.
 */
export default async function BuildingLayout({
  params,
  children,
}: LayoutProps<"/buildings/[buildingId]">) {
  const { buildingId } = await params;
  const building = await getBuilding(buildingId);
  if (!building) notFound();

  return (
    <>
      <div className="mb-4">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-xl font-semibold tracking-tight">{building.name}</h1>
          <span className="text-muted-foreground text-sm">
            {BUILDING_TYPE_LABEL[building.type]} · {building.address}
          </span>
        </div>
        <div className="mt-3">
          <BuildingTabs buildingId={building.id} buildingType={building.type} />
        </div>
      </div>
      {children}
    </>
  );
}
