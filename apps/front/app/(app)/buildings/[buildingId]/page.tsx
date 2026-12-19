import Link from "next/link";
import { notFound } from "next/navigation";

import { StatCard } from "@/components/shared/stat-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { UNIT_NOUN, monthLabel, wonPlain, wonShort } from "@/lib/format";
import { getBuildingSummary } from "@/lib/mock/api";
import { CURRENT_MONTH } from "@/lib/mock/data";

/** 건물 요약 탭(기획서 §5.2). */
export default async function BuildingSummaryPage({
  params,
}: PageProps<"/buildings/[buildingId]">) {
  const { buildingId } = await params;
  const summary = await getBuildingSummary(buildingId, CURRENT_MONTH);
  if (!summary) notFound();

  const noun = UNIT_NOUN[summary.building.type];

  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard label={`전체 ${noun}`} value={`${summary.unitCount}`} />
        <StatCard label="입주" value={`${summary.occupiedCount}`} />
        <StatCard
          label="공실"
          value={`${summary.vacantCount}`}
          tone={summary.vacantCount > 0 ? "warning" : "default"}
        />
        <StatCard label="만료 예정" value={`${summary.expiringCount}건`} hint="90일 이내" />
      </div>

      <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatCard
          label="월 청구액"
          value={wonShort(summary.billed)}
          hint={
            summary.vat > 0
              ? `${monthLabel(CURRENT_MONTH)} · 부가세 ${wonPlain(summary.vat)}원 포함`
              : monthLabel(CURRENT_MONTH)
          }
        />
        <StatCard label="수납액" value={wonShort(summary.collected)} />
        <StatCard
          label="미수액"
          value={wonShort(summary.outstanding)}
          tone={summary.outstanding > 0 ? "warning" : "default"}
        />
        <StatCard
          label="연체액"
          value={wonShort(summary.overdue)}
          tone={summary.overdue > 0 ? "danger" : "default"}
        />
      </div>

      <div className="mt-6 grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">건물 정보</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid grid-cols-[6rem_1fr] gap-y-2 text-sm">
              <dt className="text-muted-foreground">주소</dt>
              <dd>{summary.building.address}</dd>
              <dt className="text-muted-foreground">준공년도</dt>
              <dd>{summary.building.built_year ?? "—"}</dd>
              <dt className="text-muted-foreground">주차대수</dt>
              <dd>{summary.building.parking_count ?? "—"}</dd>
              <dt className="text-muted-foreground">메모</dt>
              <dd className="text-muted-foreground">{summary.building.memo ?? "—"}</dd>
            </dl>
            <p className="text-muted-foreground mt-4 text-xs">
              전체 {noun} 수는 등록된 {noun} 기준이다. 건물 전체 세대수와 실제 관리 수가 다를 수
              있다(§5.2).
            </p>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">진행 중 수리</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-2xl font-semibold tabular-nums">
              {summary.openMaintenanceCount}건
            </p>
            <Button asChild size="sm" variant="secondary" className="mt-4">
              <Link href={`/buildings/${buildingId}/maintenance`}>유지보수 보기</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  );
}
