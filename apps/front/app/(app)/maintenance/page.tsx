import { MaintenanceTable } from "@/components/maintenance/maintenance-table";
import { PageHeader } from "@/components/shared/page-header";
import { getMaintenanceRows } from "@/lib/mock/api";

/** 전체 유지보수(기획서 §5.6). */
export default async function MaintenancePage() {
  const rows = await getMaintenanceRows();
  const open = rows.filter((r) => r.maintenance.status !== "COMPLETED").length;

  return (
    <>
      <PageHeader title="유지보수" description={`전체 ${rows.length}건 · 진행 중 ${open}건`} />
      <MaintenanceTable rows={rows} showBuilding />
    </>
  );
}
