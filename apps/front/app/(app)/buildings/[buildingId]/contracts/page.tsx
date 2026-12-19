import { LeaseTable } from "@/components/contracts/lease-table";
import { LeaseTypeFilter, parseLeaseType } from "@/components/contracts/lease-type-filter";
import { EmptyState } from "@/components/shared/empty-state";
import { getLeaseRows } from "@/lib/mock/api";

/** 건물 계약 탭(기획서 §5.4). 월세·전세로 거를 수 있다(§5.3). */
export default async function BuildingContractsPage({
  params,
  searchParams,
}: PageProps<"/buildings/[buildingId]/contracts">) {
  const { buildingId } = await params;
  const leaseType = parseLeaseType((await searchParams).type);
  const rows = await getLeaseRows({ buildingId, leaseType });

  if (rows.length === 0 && !leaseType) return <EmptyState title="등록된 계약이 없습니다" />;

  return (
    <>
      <div className="mb-3">
        <LeaseTypeFilter basePath={`/buildings/${buildingId}/contracts`} current={leaseType} />
      </div>
      {rows.length === 0 ? (
        <EmptyState title="조건에 맞는 계약이 없습니다" />
      ) : (
        <LeaseTable rows={rows} />
      )}
    </>
  );
}
