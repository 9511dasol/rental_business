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
import { fullDate, wonPlain } from "@/lib/format";
import type { MaintenanceRow } from "@/lib/mock/api";

const STATUS_LABEL = {
  OPEN: "접수",
  IN_PROGRESS: "처리 중",
  COMPLETED: "완료",
} as const;

/** 유지보수 목록(기획서 §5.6). 접수 → 처리 중 → 완료로 진행한다. */
export function MaintenanceTable({
  rows,
  showBuilding,
}: {
  rows: MaintenanceRow[];
  showBuilding?: boolean;
}) {
  if (rows.length === 0) {
    return <EmptyState title="등록된 수리 건이 없습니다" />;
  }

  return (
    <div className="rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            {showBuilding && <TableHead>건물</TableHead>}
            <TableHead className="w-24">위치</TableHead>
            <TableHead>내용</TableHead>
            <TableHead className="w-24">상태</TableHead>
            <TableHead>업체</TableHead>
            <TableHead className="text-right">예상</TableHead>
            <TableHead className="text-right">실제</TableHead>
            <TableHead className="w-28">접수일</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map(({ maintenance, building, unit }) => (
            <TableRow key={maintenance.id}>
              {showBuilding && <TableCell>{building.name}</TableCell>}
              <TableCell>
                {unit ? `${unit.label}호` : <span className="text-muted-foreground">공용부</span>}
              </TableCell>
              <TableCell className="font-medium">{maintenance.title}</TableCell>
              <TableCell>
                <Badge
                  variant={maintenance.status === "COMPLETED" ? "secondary" : "outline"}
                  className="font-normal"
                >
                  {STATUS_LABEL[maintenance.status]}
                </Badge>
              </TableCell>
              <TableCell className="text-muted-foreground">{maintenance.vendor ?? "—"}</TableCell>
              <TableCell className="text-right tabular-nums">
                {maintenance.estimated_cost ? wonPlain(maintenance.estimated_cost) : "—"}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {maintenance.actual_cost ? wonPlain(maintenance.actual_cost) : "—"}
              </TableCell>
              <TableCell className="text-muted-foreground text-xs">
                {fullDate(maintenance.opened_at)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
