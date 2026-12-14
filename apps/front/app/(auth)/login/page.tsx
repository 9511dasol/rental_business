import { LoginForm } from "@/components/auth/login-form";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * 로그인(기획서 §7.1).
 * 사이드바 레이아웃 밖이어야 하므로 (auth) 라우트 그룹에 둔다.
 */
export default async function LoginPage({ searchParams }: PageProps<"/login">) {
  const { next } = await searchParams;
  // 오픈 리다이렉트 방지: 같은 사이트의 절대 경로만 허용한다.
  const target = typeof next === "string" && /^\/(?!\/)/.test(next) ? next : "/dashboard";

  return (
    <div className="flex min-h-svh items-center justify-center p-6">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>빌라매니저</CardTitle>
        </CardHeader>
        <CardContent>
          <LoginForm redirectTo={target} />
        </CardContent>
      </Card>
    </div>
  );
}
