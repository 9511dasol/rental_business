import { MaintenanceTable } from "@/components/maintenance/maintenance-table";
import { getMaintenanceRows } from "@/lib/mock/api";

/** 건물 유지보수 탭(기획서 §5.6). */
export default async function BuildingMaintenancePage({
  params,
}: PageProps<"/buildings/[buildingId]/maintenance">) {
  const { buildingId } = await params;
  const rows = await getMaintenanceRows(buildingId);

  return <MaintenanceTable rows={rows} />;
}
