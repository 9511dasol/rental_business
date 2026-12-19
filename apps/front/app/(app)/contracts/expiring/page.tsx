import { ExpiringTable } from "@/components/contracts/expiring-table";
import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { EXPIRY_WINDOW_DAYS, getExpiringLeases } from "@/lib/mock/api";

/**
 * 계약 만기 목록(기획서 §3.1.6, §5.4). 전세와 월세 모두 대상이다.
 * 끝난 계약이라도 돌려줄 보증금이 남아 있으면 목록에 계속 둔다.
 */
export default async function ExpiringContractsPage() {
  const rows = await getExpiringLeases();
  // 진행 중 계약은 만기가 가깝거나 지나서 목록에 있다. 보증금이 남은 계약과 겹칠 수 있다.
  const upcoming = rows.filter((r) => r.status === "ACTIVE").length;
  const outstanding = rows.filter((r) => r.deposit_outstanding).length;

  return (
    <>
      <PageHeader
        title="계약 만기"
        description={`만기 ${EXPIRY_WINDOW_DAYS}일 이내(지난 것 포함) ${upcoming}건 · 돌려줄 보증금이 남은 계약 ${outstanding}건`}
      />
      {rows.length === 0 ? (
        <EmptyState
          title={`${EXPIRY_WINDOW_DAYS}일 안에 만기가 오는 계약도, 돌려줄 보증금이 남은 계약도 없습니다`}
        />
      ) : (
        <ExpiringTable rows={rows} />
      )}
      <p className="text-muted-foreground mt-3 text-xs">
        보유 보증금은 보증금 기록(받은 합계 − 돌려준 합계)으로 계산한다. 계약 금액과 다르면 주황색으로
        보인다. 앱은 보증금을 받거나 돌려주지 않고 기록만 한다.
      </p>
    </>
  );
}
