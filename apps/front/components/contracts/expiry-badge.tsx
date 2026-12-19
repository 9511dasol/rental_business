import { Badge } from "@/components/ui/badge";

/**
 * 계약 만료까지 남은 날 배지(§5.4). 만료 알림 후보 D-90 / D-60 / D-30 을 따른다.
 * 30일 이하는 빨강, 90일 이하는 주황, 그보다 멀면 글자만 보인다. 지났으면 '종료'다.
 */
export function ExpiryBadge({ days }: { days: number }) {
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
