import { ChargeTable } from "@/components/payments/charge-table";
import { EmptyState } from "@/components/shared/empty-state";
import { monthLabel } from "@/lib/format";
import { getChargeRows } from "@/lib/mock/api";
import { CURRENT_MONTH } from "@/lib/mock/data";

/** 건물 수납 탭(기획서 §5.5). */
export default async function BuildingPaymentsPage({
  params,
}: PageProps<"/buildings/[buildingId]/payments">) {
  const { buildingId } = await params;
  const rows = await getChargeRows(CURRENT_MONTH, buildingId);

  if (rows.length === 0) {
    return <EmptyState title={`${monthLabel(CURRENT_MONTH)} 청구가 없습니다`} />;
  }

  return (
    <>
      <p className="text-muted-foreground mb-3 text-sm">{monthLabel(CURRENT_MONTH)} 청구</p>
      <ChargeTable rows={rows} />
    </>
  );
}
