import Link from "next/link";

import { ChargeAmount } from "@/components/payments/charge-amount";
import { ChargeBadge } from "@/components/shared/charge-badge";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { CHARGE_TYPE_LABEL, monthDay, wonPlain } from "@/lib/format";
import type { ChargeRow } from "@/lib/mock/api";

/**
 * 월별 청구 목록(기획서 §5.5). 월세와 관리비는 별도 행이다.
 * 청구액은 부가세 포함 합계다(§3.1.5). 전세 계약은 관리비 행만 있다(§3.1.6).
 */
export function ChargeTable({ rows, showBuilding }: { rows: ChargeRow[]; showBuilding?: boolean }) {
  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            {showBuilding && <TableHead>건물</TableHead>}
            <TableHead className="w-20">호수</TableHead>
            <TableHead>임차인</TableHead>
            <TableHead className="w-24">종류</TableHead>
            <TableHead className="text-right">청구액</TableHead>
            <TableHead className="text-right">수납액</TableHead>
            <TableHead className="text-right">잔액</TableHead>
            <TableHead className="w-20">납기</TableHead>
            <TableHead className="w-36">상태</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.charge.id} className="hover:bg-accent/50">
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
                {CHARGE_TYPE_LABEL[row.charge.type]}
                {row.charge.is_prorated && (
                  <Badge variant="secondary" className="ml-1.5 font-normal">
                    일할
                  </Badge>
                )}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                <ChargeAmount charge={row.charge} />
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {wonPlain(row.status.allocated)}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {row.status.balance > 0 ? (
                  <span className="font-medium">{wonPlain(row.status.balance)}</span>
                ) : (
                  <span className="text-muted-foreground">0</span>
                )}
              </TableCell>
              <TableCell className="text-muted-foreground text-xs">
                {monthDay(row.charge.due_date)}
              </TableCell>
              <TableCell>
                <ChargeBadge status={row.status} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
