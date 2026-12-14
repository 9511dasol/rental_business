import { EmptyState } from "@/components/shared/empty-state";
import { LeaseTable } from "@/components/contracts/lease-table";
import { getLeaseRows } from "@/lib/mock/api";

/** 건물 계약 탭(기획서 §5.4). */
export default async function BuildingContractsPage({
  params,
}: PageProps<"/buildings/[buildingId]/contracts">) {
  const { buildingId } = await params;
  const rows = await getLeaseRows(buildingId);

  if (rows.length === 0) return <EmptyState title="등록된 계약이 없습니다" />;
  return <LeaseTable rows={rows} />;
}
