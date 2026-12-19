import Link from "next/link";

import { LeaseTable } from "@/components/contracts/lease-table";
import { LeaseTypeFilter, parseLeaseType } from "@/components/contracts/lease-type-filter";
import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Button } from "@/components/ui/button";
import { LEASE_TYPE_LABEL } from "@/lib/format";
import { getLeaseRows } from "@/lib/mock/api";

/** 전체 계약(기획서 §5.4). 만료가 가까운 순으로 정렬한다. 월세·전세로 거를 수 있다(§5.3). */
export default async function ContractsPage({ searchParams }: PageProps<"/contracts">) {
  const leaseType = parseLeaseType((await searchParams).type);
  const rows = await getLeaseRows({ leaseType });

  const scope = leaseType ? `${LEASE_TYPE_LABEL[leaseType]} ` : "";

  return (
    <>
      <PageHeader
        title="전체 계약"
        description={`${scope}${rows.length}건 · 만료가 가까운 순`}
        actions={
          <>
            <LeaseTypeFilter basePath="/contracts" current={leaseType} />
            <Button asChild size="sm" variant="outline">
              <Link href="/contracts/expiring">계약 만기 보기</Link>
            </Button>
          </>
        }
      />
      {rows.length === 0 ? (
        <EmptyState title="조건에 맞는 계약이 없습니다" />
      ) : (
        <LeaseTable rows={rows} showBuilding />
      )}
    </>
  );
}
