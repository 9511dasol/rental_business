import { NextResponse, type NextRequest } from "next/server";

import {
  ACCESS_COOKIE,
  COOKIE_OPTIONS,
  REFRESH_COOKIE,
  needsRefresh,
} from "@/lib/server/session";

/**
 * 인증 게이트와 토큰 갱신.
 *
 * Next 16에서 `middleware.ts`가 `proxy.ts`로 이름이 바뀌었다. 함수명도 `proxy`다.
 *
 * 여기서 하는 일은 두 가지다.
 *   1. 세션이 없으면 /login 으로 보낸다 (UX 목적)
 *   2. 액세스 토큰이 곧 만료되면 refresh 토큰으로 갱신해 쿠키를 새로 심는다
 *
 * 2번을 여기서 하는 이유: 서버 컴포넌트는 쿠키를 읽을 수만 있고 쓸 수 없다.
 * 갱신된 토큰을 저장할 수 있는 곳이 proxy, 라우트 핸들러, 서버 액션뿐이다.
 *
 * **이것만으로 인가가 끝나지 않는다.** Next.js 문서도 proxy에만 기대지 말라고
 * 명시한다. 실제 권한 검사는 백엔드가 JWT를 검증하고 owner_id로 거르는 쪽이다.
 * 여기는 로그인 화면으로 보내주는 편의 계층이다.
 */

const PUBLIC_PATHS = ["/login", "/api/auth"];

export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  if (PUBLIC_PATHS.some((path) => pathname.startsWith(path))) {
    return NextResponse.next();
  }

  const accessToken = request.cookies.get(ACCESS_COOKIE)?.value;
  const refreshToken = request.cookies.get(REFRESH_COOKIE)?.value;

  if (accessToken && !needsRefresh(accessToken)) {
    return NextResponse.next();
  }

  if (refreshToken) {
    const refreshed = await tryRefresh(request, refreshToken);
    if (refreshed) return refreshed;
  }

  // API 경로를 /login 으로 리다이렉트하면 안 된다. 브라우저 fetch 는 리다이렉트를
  // 그대로 따라가서 JSON 대신 로그인 페이지 HTML을 받고, 호출부의 에러 처리가
  // 조용히 깨진다. 화면 이동은 응답을 받은 클라이언트가 판단할 일이다.
  if (pathname.startsWith("/api/")) {
    return unauthorizedJson();
  }

  return redirectToLogin(request);
}

function unauthorizedJson(): NextResponse {
  const response = NextResponse.json({ detail: "로그인이 필요합니다." }, { status: 401 });
  response.cookies.delete(ACCESS_COOKIE);
  response.cookies.delete(REFRESH_COOKIE);
  return response;
}

async function tryRefresh(
  request: NextRequest,
  refreshToken: string,
): Promise<NextResponse | null> {
  const ref = process.env.SUPABASE_PROJECT_REF;
  const anonKey = process.env.SUPABASE_ANON_KEY;
  if (!ref || !anonKey) return null;

  try {
    const response = await fetch(
      `https://${ref}.supabase.co/auth/v1/token?grant_type=refresh_token`,
      {
        method: "POST",
        headers: {
          apikey: anonKey,
          Authorization: `Bearer ${anonKey}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ refresh_token: refreshToken }),
        cache: "no-store",
      },
    );
    if (!response.ok) return null;

    const payload = await response.json();
    if (!payload.access_token || !payload.refresh_token) return null;

    const next = NextResponse.next();
    next.cookies.set(ACCESS_COOKIE, payload.access_token, {
      ...COOKIE_OPTIONS,
      maxAge: 60 * 60,
    });
    next.cookies.set(REFRESH_COOKIE, payload.refresh_token, {
      ...COOKIE_OPTIONS,
      maxAge: 60 * 60 * 24 * 30,
    });
    return next;
  } catch {
    // 네트워크 문제로 갱신에 실패한 것까지 로그아웃으로 처리하지는 않는다.
    // null을 돌려주면 호출부가 /login 으로 보낸다.
    return null;
  }
}

function redirectToLogin(request: NextRequest): NextResponse {
  const url = request.nextUrl.clone();
  url.pathname = "/login";
  url.search = "";
  // 로그인 후 원래 가려던 곳으로 돌려보낸다.
  if (request.nextUrl.pathname !== "/") {
    url.searchParams.set("next", request.nextUrl.pathname);
  }

  const response = NextResponse.redirect(url);
  response.cookies.delete(ACCESS_COOKIE);
  response.cookies.delete(REFRESH_COOKIE);
  return response;
}

export const config = {
  matcher: [
    // 정적 자산과 메타데이터 파일은 제외한다. 빼지 않으면 CSS·이미지까지
    // 로그인 검사에 걸려 화면이 깨진다.
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico)$).*)",
  ],
};
