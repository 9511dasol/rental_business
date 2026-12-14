import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { chargeStatusLabel, chargeStatusTone, type ChargeStatus } from "@/lib/mock/billing";

const TONE_CLASS: Record<ReturnType<typeof chargeStatusTone>, string> = {
  paid: "border-emerald-600/30 bg-emerald-600/10 text-emerald-700 dark:text-emerald-400",
  overdue: "border-red-600/30 bg-red-600/10 text-red-700 dark:text-red-400",
  partial: "border-amber-600/30 bg-amber-600/10 text-amber-700 dark:text-amber-500",
  scheduled: "border-border bg-muted text-muted-foreground",
  canceled: "border-border bg-transparent text-muted-foreground line-through",
};

/**
 * 청구 상태 배지. 상태는 저장된 값이 아니라 납기와 배분액에서 산출된 것이다(§3.1.3).
 * '부분 납부 · 연체'처럼 두 축이 겹칠 수 있어 단일 enum으로 쓰지 않는다.
 */
export function ChargeBadge({ status }: { status: ChargeStatus | null }) {
  if (!status) return <span className="text-muted-foreground text-xs">—</span>;

  return (
    <Badge variant="outline" className={cn("font-normal", TONE_CLASS[chargeStatusTone(status)])}>
      {chargeStatusLabel(status)}
    </Badge>
  );
}
