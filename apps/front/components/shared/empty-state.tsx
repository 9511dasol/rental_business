import type { ReactNode } from "react";

/** 데이터가 없을 때. 기획서 §4.3의 '등록 건물 없음' 같은 경우에 쓴다. */
export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="border-border flex flex-col items-center justify-center rounded-lg border border-dashed px-6 py-14 text-center">
      <p className="text-sm font-medium">{title}</p>
      {description && <p className="text-muted-foreground mt-1 max-w-sm text-sm">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** 아직 만들지 않은 화면. 어느 단계에서 채울지 명시한다. */
export function PlannedSection({ title, step }: { title: string; step: string }) {
  return (
    <EmptyState
      title={title}
      description={`이 화면은 기획서 ${step} 단계에서 구현한다. 지금은 이동 경로만 확인할 수 있다.`}
    />
  );
}
