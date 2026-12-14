import { NextResponse, type NextRequest } from "next/server";

import { serverEnv } from "@/lib/server/env";
import { ACCESS_COOKIE } from "@/lib/server/session";

/**
 * 브라우저 -> FastAPI 프록시.
 *
 * 클라이언트 컴포넌트에서 API를 호출해야 할 때(폼 제출, 삭제 버튼 등) 쓴다.
 * 쿠키의 토큰을 Authorization 헤더로 바꿔 붙이므로, 브라우저는 토큰을 모른 채
 * 요청만 보내면 된다.
 *
 * 서버 컴포넌트는 이 경로를 쓰지 않는다. lib/server/api.ts 로 백엔드에 직접 간다.
 *
 *   /api/backend/buildings?type=VILLA  ->  {BACKEND}/buildings?type=VILLA
 */

const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "host",
  "content-length",
]);

async function handler(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const token = request.cookies.get(ACCESS_COOKIE)?.value;
  if (!token) {
    return NextResponse.json({ detail: "로그인이 필요합니다." }, { status: 401 });
  }

  const { path } = await context.params;
  const target = `${serverEnv.backendUrl}/${path.join("/")}${request.nextUrl.search}`;

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });
  // 쿠키는 백엔드로 넘기지 않는다. 백엔드가 아는 것은 Bearer 토큰뿐이어야 한다.
  headers.delete("cookie");
  headers.set("Authorization", `Bearer ${token}`);

  const hasBody = request.method !== "GET" && request.method !== "HEAD";

  let response: Response;
  try {
    response = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "API 서버에 연결할 수 없습니다." }, { status: 502 });
  }

  // 204 등 본문 없는 응답에 본문을 붙이면 런타임이 거부한다.
  const body = response.status === 204 || response.status === 304 ? null : response.body;

  return new NextResponse(body, {
    status: response.status,
    headers: { "Content-Type": response.headers.get("Content-Type") ?? "application/json" },
  });
}

export {
  handler as GET,
  handler as POST,
  handler as PATCH,
  handler as PUT,
  handler as DELETE,
};
