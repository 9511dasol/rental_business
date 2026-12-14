import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { fullDate, wonPlain } from "@/lib/format";
import type { LeaseRow } from "@/lib/mock/api";

/**
 * 계약 목록(기획서 §5.4).
 * 만료 알림 후보는 D-90 / D-60 / D-30이며 채널과 기준은 아직 미정이다.
 */
function expiryBadge(days: number) {
  if (days < 0) return <Badge variant="secondary">종료</Badge>;
  if (days <= 30)
    return (
      <Badge variant="destructive" className="font-normal">
        D-{days}
      </Badge>
    );
  if (days <= 90)
    return (
      <Badge
        variant="outline"
        className="border-amber-600/30 bg-amber-600/10 font-normal text-amber-700 dark:text-amber-500"
      >
        D-{days}
      </Badge>
    );
  return <span className="text-muted-foreground text-xs">D-{days}</span>;
}

export function LeaseTable({ rows, showBuilding }: { rows: LeaseRow[]; showBuilding?: boolean }) {
  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            {showBuilding && <TableHead>건물</TableHead>}
            <TableHead className="w-20">호수</TableHead>
            <TableHead>임차인</TableHead>
            <TableHead className="text-right">보증금</TableHead>
            <TableHead className="text-right">월세</TableHead>
            <TableHead className="text-right">관리비</TableHead>
            <TableHead>계약 기간</TableHead>
            <TableHead className="w-24">만료</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.lease.id} className="hover:bg-accent/50">
              {showBuilding && (
                <TableCell>
                  <Link
                    href={`/buildings/${row.building.id}`}
                    className="underline-offset-4 hover:underline"
                  >
                    {row.building.name}
                  </Link>
                </TableCell>
              )}
              <TableCell className="font-medium">
                <Link
                  href={`/buildings/${row.building.id}/units/${row.unit.id}`}
                  className="underline-offset-4 hover:underline"
                >
                  {row.unit.label}
                </Link>
              </TableCell>
              <TableCell>{row.tenant.name}</TableCell>
              <TableCell className="text-right tabular-nums">
                {wonPlain(row.lease.deposit)}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {wonPlain(row.lease.monthly_rent)}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {wonPlain(row.lease.maintenance_fee)}
              </TableCell>
              <TableCell className="text-muted-foreground text-xs">
                {fullDate(row.lease.start_date)} ~ {fullDate(row.lease.end_date)}
              </TableCell>
              <TableCell>{expiryBadge(row.daysToExpiry)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
