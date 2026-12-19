import Link from "next/link";

import { ExpiryBadge } from "@/components/contracts/expiry-badge";
import { LeaseTypeBadge, MaintenanceTerm, RentTerm } from "@/components/contracts/lease-terms";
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

/** 계약 목록(기획서 §5.4). 전세는 월세 칸에 '전세'로 적는다(§5.3). */
export function LeaseTable({ rows, showBuilding }: { rows: LeaseRow[]; showBuilding?: boolean }) {
  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            {showBuilding && <TableHead>건물</TableHead>}
            <TableHead className="w-20">호수</TableHead>
            <TableHead>임차인</TableHead>
            <TableHead className="w-16">유형</TableHead>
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
              <TableCell>
                <LeaseTypeBadge type={row.lease.lease_type} />
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {wonPlain(row.lease.deposit)}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                <RentTerm lease={row.lease} />
              </TableCell>
              <TableCell className="text-right tabular-nums">
                <MaintenanceTerm lease={row.lease} />
              </TableCell>
              <TableCell className="text-muted-foreground text-xs">
                {fullDate(row.lease.start_date)} ~ {fullDate(row.lease.end_date)}
              </TableCell>
              <TableCell>
                <ExpiryBadge days={row.daysToExpiry} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
