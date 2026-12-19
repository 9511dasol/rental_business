import Link from "next/link";
import { notFound } from "next/navigation";

import { LeaseTypeBadge, MaintenanceTerm, RentTerm } from "@/components/contracts/lease-terms";
import { LeaseTypeFilter, parseLeaseType } from "@/components/contracts/lease-type-filter";
import { ChargeBadge } from "@/components/shared/charge-badge";
import { EmptyState } from "@/components/shared/empty-state";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { UNIT_NOUN, daysBetween, josa, monthLabel, wonPlain } from "@/lib/format";
import { getBuilding, getUnitRows } from "@/lib/mock/api";
import { CURRENT_MONTH, TODAY } from "@/lib/mock/data";

/**
 * 호실 목록(기획서 §5.3). 행을 누르면 호실 상세로 간다.
 * 월세·전세로 거르면 그 유형의 계약이 있는 호실만 남는다(공실은 빠진다).
 */
export default async function UnitsPage({
  params,
  searchParams,
}: PageProps<"/buildings/[buildingId]/units">) {
  const { buildingId } = await params;
  const building = await getBuilding(buildingId);
  if (!building) notFound();

  const leaseType = parseLeaseType((await searchParams).type);
  const all = await getUnitRows(buildingId, CURRENT_MONTH);
  const rows = all.filter((row) => !leaseType || row.lease?.lease_type === leaseType);
  const noun = UNIT_NOUN[building.type];

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-muted-foreground text-sm">
          {monthLabel(CURRENT_MONTH)} 수납 기준 · 전체 {all.length}
          {noun}
          {leaseType && ` 중 ${rows.length}${noun}`}
        </p>
        <LeaseTypeFilter basePath={`/buildings/${buildingId}/units`} current={leaseType} />
      </div>

      {rows.length === 0 ? (
        <EmptyState title={`조건에 맞는 ${josa.iGa(noun)} 없습니다`} />
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-20">호수</TableHead>
                <TableHead>임차인</TableHead>
                <TableHead className="w-16">유형</TableHead>
                <TableHead className="text-right">보증금</TableHead>
                <TableHead className="text-right">월세</TableHead>
                <TableHead className="text-right">관리비</TableHead>
                <TableHead className="w-36">월세 수납</TableHead>
                <TableHead className="w-36">관리비 수납</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.unit.id} className="hover:bg-accent/50">
                  <TableCell className="font-medium">
                    <Link
                      href={`/buildings/${buildingId}/units/${row.unit.id}`}
                      className="block underline-offset-4 hover:underline"
                    >
                      {row.unit.label}
                    </Link>
                  </TableCell>

                  <TableCell>
                    {row.tenant ? (
                      row.tenant.name
                    ) : (
                      <span className="flex items-center gap-2">
                        <Badge
                          variant="outline"
                          className="border-amber-600/30 bg-amber-600/10 font-normal text-amber-700 dark:text-amber-500"
                        >
                          공실
                        </Badge>
                        {row.unit.vacancy_started_at && (
                          <span className="text-muted-foreground text-xs">
                            {daysBetween(row.unit.vacancy_started_at, TODAY)}일째
                          </span>
                        )}
                      </span>
                    )}
                  </TableCell>
                  <TableCell>{row.lease && <LeaseTypeBadge type={row.lease.lease_type} />}</TableCell>

                  <TableCell className="text-right tabular-nums">
                    {row.lease ? wonPlain(row.lease.deposit) : askingOrDash(row.unit.asking_deposit)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.lease ? <RentTerm lease={row.lease} /> : askingOrDash(row.unit.asking_rent)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {row.lease ? (
                      <MaintenanceTerm lease={row.lease} />
                    ) : (
                      askingOrDash(row.unit.asking_maintenance_fee)
                    )}
                  </TableCell>

                  <TableCell>
                    <ChargeBadge status={row.rent} />
                  </TableCell>
                  <TableCell>
                    <ChargeBadge status={row.fee} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      <p className="text-muted-foreground mt-3 text-xs">
        공실 행의 금액은 희망 조건이며 실제 계약 금액과 구분된다(§5.3). 전세 계약은 월세 청구가
        없어 관리비 수납만 본다(§3.1.6).
      </p>
    </>
  );
}

function askingOrDash(amount: number | null) {
  return amount === null ? (
    <span className="text-muted-foreground">—</span>
  ) : (
    <span className="text-muted-foreground">{wonPlain(amount)}</span>
  );
}
