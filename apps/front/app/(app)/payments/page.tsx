import { ChargeTable } from "@/components/payments/charge-table";
import { PageHeader } from "@/components/shared/page-header";
import { StatCard } from "@/components/shared/stat-card";
import { monthLabel, wonShort } from "@/lib/format";
import { getChargeRows } from "@/lib/mock/api";
import { CURRENT_MONTH } from "@/lib/mock/data";

/**
 * 전체 수납(기획서 §5.5).
 * 건물별 집계의 합이 여기 전체 집계와 일치해야 한다(§9 검증 시나리오 7).
 */
export default async function PaymentsPage() {
  const rows = await getChargeRows(CURRENT_MONTH);

  const billed = rows.reduce((sum, r) => sum + r.charge.amount, 0);
  const collected = rows.reduce((sum, r) => sum + r.status.allocated, 0);
  const outstanding = rows.reduce((sum, r) => sum + r.status.balance, 0);
  const overdue = rows.reduce((sum, r) => sum + (r.status.overdue ? r.status.balance : 0), 0);

  return (
    <>
      <PageHeader title="전체 수납" description={monthLabel(CURRENT_MONTH)} />

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="청구액" value={wonShort(billed)} />
        <StatCard label="수납액" value={wonShort(collected)} />
        <StatCard
          label="미수액"
          value={wonShort(outstanding)}
          tone={outstanding > 0 ? "warning" : "default"}
        />
        <StatCard
          label="연체액"
          value={wonShort(overdue)}
          tone={overdue > 0 ? "danger" : "default"}
        />
      </div>

      <ChargeTable rows={rows} showBuilding />

      <p className="text-muted-foreground mt-3 text-xs">
        부동산 유형·건물·월 필터는 §9 6번 단계에서 붙인다.
      </p>
    </>
  );
}
