import Link from "next/link";
import { notFound } from "next/navigation";

import { EmptyState } from "@/components/shared/empty-state";
import { PageHeader } from "@/components/shared/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { BUILDING_TYPE_LABEL, UNIT_NOUN, josa, wonShort } from "@/lib/format";
import { getBuildingSummary, getBuildingsByType } from "@/lib/mock/api";
import { CURRENT_MONTH } from "@/lib/mock/data";
import { TYPE_BY_SLUG } from "@/lib/nav";

/** 유형별 건물 목록(기획서 §5.2). */
export default async function PropertiesPage({ params }: PageProps<"/properties/[type]">) {
  const { type: slug } = await params;
  const type = TYPE_BY_SLUG[slug];
  if (!type) notFound();

  const buildings = await getBuildingsByType(type);
  const summaries = await Promise.all(
    buildings.map((building) => getBuildingSummary(building.id, CURRENT_MONTH)),
  );

  const typeLabel = BUILDING_TYPE_LABEL[type];
  const unitNoun = UNIT_NOUN[type];

  return (
    <>
      <PageHeader
        title={typeLabel}
        description={`등록된 ${typeLabel} ${buildings.length}건`}
        actions={
          <Button size="sm" disabled>
            건물 추가
          </Button>
        }
      />

      {buildings.length === 0 ? (
        // §4.3 등록 건물이 없을 때
        <EmptyState
          title={`등록된 ${josa.iGa(typeLabel)} 없습니다`}
          description={`${josa.eulReul(typeLabel)} 추가하면 여기와 상단 건물 목록에 나타납니다.`}
          action={
            <Button size="sm" disabled>
              건물 추가
            </Button>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {summaries.map(
            (summary) =>
              summary && (
                <Card key={summary.building.id} className="gap-0 py-0">
                  <CardContent className="p-5">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <h2 className="truncate font-medium">{summary.building.name}</h2>
                        <p className="text-muted-foreground mt-0.5 truncate text-xs">
                          {summary.building.address}
                        </p>
                      </div>
                      <Button asChild size="sm" variant="secondary" className="shrink-0">
                        <Link href={`/buildings/${summary.building.id}`}>관리</Link>
                      </Button>
                    </div>

                    <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
                      <Stat label={`전체 ${unitNoun}`} value={`${summary.unitCount}`} />
                      <Stat label="입주" value={`${summary.occupiedCount}`} />
                      <Stat
                        label="공실"
                        value={`${summary.vacantCount}`}
                        highlight={summary.vacantCount > 0}
                      />
                    </dl>

                    <div className="text-muted-foreground mt-4 flex items-center justify-between border-t pt-3 text-xs">
                      <span>월 청구 {wonShort(summary.billed)}</span>
                      {summary.overdue > 0 ? (
                        <span className="font-medium text-red-600 dark:text-red-500">
                          연체 {wonShort(summary.overdue)}
                        </span>
                      ) : (
                        <span>연체 없음</span>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ),
          )}
        </div>
      )}
    </>
  );
}

function Stat({
  label,
  value,
  highlight,
}: {
  label: string;
  value: string;
  highlight?: boolean;
}) {
  return (
    <div className="bg-muted/50 rounded-md py-2">
      <dt className="text-muted-foreground text-[11px]">{label}</dt>
      <dd
        className={
          highlight
            ? "mt-0.5 font-semibold tabular-nums text-amber-600 dark:text-amber-500"
            : "mt-0.5 font-semibold tabular-nums"
        }
      >
        {value}
      </dd>
    </div>
  );
}
