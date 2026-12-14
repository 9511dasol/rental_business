import { LeaseTable } from "@/components/contracts/lease-table";
import { PageHeader } from "@/components/shared/page-header";
import { getLeaseRows } from "@/lib/mock/api";

/** 전체 계약(기획서 §5.4). 만료가 가까운 순으로 정렬한다. */
export default async function ContractsPage() {
  const rows = await getLeaseRows();

  return (
    <>
      <PageHeader
        title="전체 계약"
        description={`${rows.length}건 · 만료가 가까운 순`}
      />
      <LeaseTable rows={rows} showBuilding />
    </>
  );
}
