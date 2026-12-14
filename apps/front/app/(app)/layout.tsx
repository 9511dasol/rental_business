import { AppSidebar } from "@/components/layout/app-sidebar";
import { BuildingNavbar } from "@/components/layout/building-navbar";
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { TooltipProvider } from "@/components/ui/tooltip";
import { getBuildings } from "@/lib/mock/api";
import { apiFetch } from "@/lib/server/api";

interface Me {
  id: string;
  display_name: string | null;
  email: string | null;
}

/**
 * 공통 레이아웃(기획서 §4.1).
 *   좌측 사이드바 = 서비스 전체 이동 + 부동산 유형
 *   상단 바       = 선택한 유형에 속한 건물 목록
 *   하단 콘텐츠   = 각 페이지
 *
 * 건물 목록을 서버에서 한 번 읽어 넘긴다. 클라이언트 컴포넌트는 현재 경로로
 * 활성 상태만 판단한다.
 */
/**
 * 이 그룹의 모든 화면은 로그인한 사용자 기준 데이터다. 빌드 시점에 그릴 수 없으므로
 * 그룹 전체를 동적으로 선언한다. 하위 라우트에 그대로 상속된다.
 */
export const dynamic = "force-dynamic";

export default async function AppLayout({ children }: LayoutProps<"/">) {
  // /me 는 실제 백엔드에서 온다. 나머지 데이터는 아직 더미이며 §9 6번에서 교체한다.
  // 토큰이 없거나 만료됐으면 apiFetch 가 /login 으로 보낸다.
  const [me, buildings] = await Promise.all([apiFetch<Me>("/me"), getBuildings()]);

  return (
    <TooltipProvider delayDuration={300}>
      <SidebarProvider>
        <AppSidebar
          buildings={buildings}
          user={{ email: me.email ?? "", displayName: me.display_name }}
        />
        <SidebarInset>
          <header className="bg-background/95 supports-[backdrop-filter]:bg-background/70 sticky top-0 z-10 flex h-14 shrink-0 items-center gap-2 border-b px-4 backdrop-blur">
            <SidebarTrigger className="-ml-1" />
            <BuildingNavbar buildings={buildings} />
          </header>
          <main className="flex-1 p-4 md:p-6">{children}</main>
        </SidebarInset>
      </SidebarProvider>
    </TooltipProvider>
  );
}
