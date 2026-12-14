import { PageHeader } from "@/components/shared/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="설정" />
      <Card>
        <CardHeader>
          <CardTitle className="text-base">현재 상태</CardTitle>
        </CardHeader>
        <CardContent className="text-sm">
          <dl className="grid grid-cols-[8rem_1fr] gap-y-2">
            <dt className="text-muted-foreground">데이터</dt>
            <dd>더미 (lib/mock) — API 연결은 §9 4번 단계</dd>
            <dt className="text-muted-foreground">로그인</dt>
            <dd>미구현 — Supabase Auth는 §9 4번 단계</dd>
            <dt className="text-muted-foreground">기준 시간대</dt>
            <dd>Asia/Seoul</dd>
          </dl>
        </CardContent>
      </Card>
    </>
  );
}
