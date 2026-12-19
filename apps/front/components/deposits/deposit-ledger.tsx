import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { DEPOSIT_KIND_LABEL, fullDate, won, wonPlain } from "@/lib/format";
import type { DepositEntry, DepositSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

/**
 * 계약 한 건의 보증금 기록(기획서 §3.1.6, §5.4).
 * 앱은 보증금을 받거나 맡지 않고, 받은 날·돌려준 날과 금액만 적는다.
 * 보증금은 청구·수납과 섞지 않으므로 수납 합계와 미수액에 들어가지 않는다.
 */
export function DepositLedger({
  summary,
  title = "보증금 기록",
  outstanding,
}: {
  summary: DepositSummary;
  title?: string;
  /** 끝난 계약인데 돌려줄 보증금이 남았다. 이때는 불일치보다 이 사실을 보인다. */
  outstanding?: boolean;
}) {
  return (
    <Card className="mt-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {title}
          {outstanding ? <OutstandingBadge /> : summary.mismatch && <MismatchBadge />}
        </CardTitle>
      </CardHeader>
      <CardContent className="px-0 pb-0">
        <DepositTotals summary={summary} />
        {summary.entries.length === 0 ? (
          <p className="text-muted-foreground px-6 pb-6 text-sm">
            기록이 없습니다. 앱에 등록하기 전에 받은 보증금은 &lsquo;등록 전에 받은 보증금&rsquo; 한
            건으로 넣어야 보유 보증금이 맞게 나옵니다.
          </p>
        ) : (
          <EntryTable entries={summary.entries} />
        )}
      </CardContent>
    </Card>
  );
}

function MismatchBadge() {
  return (
    <Badge
      variant="outline"
      className="border-amber-600/30 bg-amber-600/10 font-normal text-amber-700 dark:text-amber-500"
    >
      계약 금액과 다름
    </Badge>
  );
}

function OutstandingBadge() {
  return (
    <Badge variant="destructive" className="font-normal">
      돌려줄 보증금 남음
    </Badge>
  );
}

function DepositTotals({ summary }: { summary: DepositSummary }) {
  const planned = summary.planned_in > 0 || summary.planned_out > 0;

  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-2 px-6 pb-4 text-sm sm:grid-cols-4">
      <Total label="계약 보증금" value={won(summary.deposit)} />
      <Total
        label="보유 보증금"
        value={won(summary.held)}
        className={cn(summary.mismatch && "text-amber-700 dark:text-amber-500")}
      />
      <Total label="받은 합계" value={won(summary.received)} />
      <Total label="돌려준 합계" value={won(summary.returned)} />
      {planned && (
        <>
          <Total label="받을 예정" value={won(summary.planned_in)} muted />
          <Total label="돌려줄 예정" value={won(summary.planned_out)} muted />
        </>
      )}
    </dl>
  );
}

function Total({
  label,
  value,
  muted,
  className,
}: {
  label: string;
  value: string;
  muted?: boolean;
  className?: string;
}) {
  return (
    <div>
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className={cn("font-medium tabular-nums", muted && "text-muted-foreground", className)}>
        {value}
      </dd>
    </div>
  );
}

function EntryTable({ entries }: { entries: DepositEntry[] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="w-32">날짜</TableHead>
          <TableHead>종류</TableHead>
          <TableHead className="text-right">받음</TableHead>
          <TableHead className="text-right">돌려줌</TableHead>
          <TableHead>메모</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {entries.map((entry) => (
          <EntryRow key={entry.id} entry={entry} />
        ))}
      </TableBody>
    </Table>
  );
}

/** 취소한 기록은 지우지 않고 줄을 그어 남긴다. 실제 날짜가 없으면 예정이다. */
function EntryRow({ entry }: { entry: DepositEntry }) {
  const canceled = entry.canceled_at !== null;
  const amount = <span className={cn(canceled && "line-through")}>{wonPlain(entry.amount)}</span>;

  return (
    <TableRow className={cn(canceled && "text-muted-foreground")}>
      <TableCell className="text-xs">
        {entry.occurred_on === null ? (
          <span className="flex items-center gap-1.5">
            <Badge variant="secondary" className="font-normal">
              예정
            </Badge>
            {entry.due_date && fullDate(entry.due_date)}
          </span>
        ) : (
          fullDate(entry.occurred_on)
        )}
      </TableCell>
      <TableCell className={cn(canceled && "line-through")}>
        {DEPOSIT_KIND_LABEL[entry.kind]}
      </TableCell>
      <TableCell className="text-right tabular-nums">
        {entry.direction === "IN" ? amount : null}
      </TableCell>
      <TableCell className="text-right tabular-nums">
        {entry.direction === "OUT" ? amount : null}
      </TableCell>
      <TableCell className="text-muted-foreground text-xs">
        {canceled ? `취소 · ${entry.canceled_reason ?? "사유 없음"}` : (entry.memo ?? "")}
      </TableCell>
    </TableRow>
  );
}
