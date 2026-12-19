import Link from "next/link";

import { ExpiryBadge } from "@/components/contracts/expiry-badge";
import { LeaseTypeBadge } from "@/components/contracts/lease-terms";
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
import type { ExpiringLease } from "@/lib/types";

/**
 * 계약 만기 목록(§3.1.6). 돌려줄 보증금을 미리 준비하게 하려는 목록이다.
 * 계약에 적은 보증금과 기록으로 계산한 보유 보증금을 나란히 보이고, 둘이 다르면 보유 보증금을
 * 주황색으로 칠한다.
 */
export function ExpiringTable({ rows }: { rows: ExpiringLease[] }) {
  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>건물</TableHead>
            <TableHead className="w-20">호수</TableHead>
            <TableHead>임차인</TableHead>
            <TableHead className="w-16">유형</TableHead>
            <TableHead>만기일</TableHead>
            <TableHead className="w-40">남은 날</TableHead>
            <TableHead className="text-right">보증금</TableHead>
            <TableHead className="text-right">보유 보증금</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.lease_id} className="hover:bg-accent/50">
              <TableCell>
                <Link
                  href={`/buildings/${row.building_id}`}
                  className="underline-offset-4 hover:underline"
                >
                  {row.building_name}
                </Link>
              </TableCell>
              <TableCell className="font-medium">
                <Link
                  href={`/buildings/${row.building_id}/units/${row.unit_id}`}
                  className="underline-offset-4 hover:underline"
                >
                  {row.unit_label}
                </Link>
              </TableCell>
              <TableCell>{row.tenant_name}</TableCell>
              <TableCell>
                <LeaseTypeBadge type={row.lease_type} />
              </TableCell>
              <TableCell className="text-muted-foreground text-xs">
                {fullDate(row.end_date)}
              </TableCell>
              <TableCell>
                <ExpiryCell row={row} />
              </TableCell>
              <TableCell className="text-right tabular-nums">{wonPlain(row.deposit)}</TableCell>
              <TableCell className="text-right tabular-nums">
                {row.deposit_mismatch ? (
                  <span className="text-amber-700 dark:text-amber-500">
                    {wonPlain(row.held_deposit)}
                  </span>
                ) : (
                  <span className="text-muted-foreground">{wonPlain(row.held_deposit)}</span>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

/** 끝났는데 돌려줄 보증금이 남은 계약은 남은 날보다 그 사실을 먼저 보인다. */
function ExpiryCell({ row }: { row: ExpiringLease }) {
  if (row.deposit_outstanding) {
    return (
      <Badge variant="destructive" className="font-normal">
        돌려줄 보증금 남음
      </Badge>
    );
  }
  if (row.days_left < 0) {
    return <span className="text-xs">{-row.days_left}일 지남</span>;
  }
  return <ExpiryBadge days={row.days_left} />;
}
