import Link from "next/link";

import { PageHeader } from "@/components/shared/page-header";
import { StatCard } from "@/components/shared/stat-card";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { monthLabel, won, wonShort } from "@/lib/format";
import { getDashboard } from "@/lib/mock/api";
import { CURRENT_MONTH } from "@/lib/mock/data";

const ATTENTION_LABEL = {
  OVERDUE: "연체",
  EXPIRING: "만료 예정",
  MAINTENANCE: "수리",
} as const;

const ATTENTION_ORDER = ["OVERDUE", "EXPIRING", "MAINTENANCE"] as const;

/**
 * 대시보드(기획서 §5.1).
 * 통계만 늘어놓지 않고 '오늘 처리해야 할 일'을 같이 보여주는 것이 핵심이다.
 */
export default async function DashboardPage() {
  const data = await getDashboard(CURRENT_MONTH);

  return (
    <>
      <PageHeader
        title="대시보드"
        description={`${monthLabel(data.month)} 기준`}
        actions={
          <Badge variant="outline" className="font-normal">
            더미 데이터
          </Badge>
        }
      />

      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="월 청구액" value={wonShort(data.billed)} />
        <StatCard label="수납액" value={wonShort(data.collected)} />
        <StatCard
          label="미수액"
          value={wonShort(data.outstanding)}
          hint="납기 전후 모두 포함"
          tone={data.outstanding > 0 ? "warning" : "default"}
        />
        <StatCard
          label="연체액"
          value={wonShort(data.overdue)}
          hint="납기가 지난 잔액만"
          tone={data.overdue > 0 ? "danger" : "default"}
        />
      </section>

      <section className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label="전체 호실" value={`${data.unitCount}실`} />
        <StatCard label="입주" value={`${data.occupiedCount}실`} />
        <StatCard
          label="공실"
          value={`${data.vacantCount}실`}
          tone={data.vacantCount > 0 ? "warning" : "default"}
        />
        <StatCard label="만료 예정" value={`${data.expiringCount}건`} hint="90일 이내" />
      </section>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle className="text-base">확인할 일</CardTitle>
        </CardHeader>
        <CardContent className="px-0 pb-0">
          <ul className="divide-border divide-y border-t">
            {ATTENTION_ORDER.flatMap((kind) =>
              data.attention.filter((item) => item.kind === kind),
            ).map((item, index) => (
              <li key={`${item.kind}-${index}`}>
                <Link
                  href={item.href}
                  className="hover:bg-accent flex items-center gap-3 px-6 py-3 transition-colors"
                >
                  <Badge
                    variant={item.kind === "OVERDUE" ? "destructive" : "secondary"}
                    className="shrink-0 font-normal"
                  >
                    {ATTENTION_LABEL[item.kind]}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate text-sm">{item.title}</span>
                  <span className="text-muted-foreground shrink-0 text-xs">{item.detail}</span>
                </Link>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <p className="text-muted-foreground mt-4 text-xs">
        실제 월 입금액은 {won(data.collected)}이며, 이는 청구 월 기준 수납액과 다를 수 있다(§5.1).
      </p>
    </>
  );
}
