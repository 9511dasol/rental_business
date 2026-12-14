import { NextResponse } from "next/server";

import { clearSession } from "@/lib/server/session";

/**
 * 로그아웃. 쿠키만 지운다.
 *
 * Supabase 쪽 세션 무효화(/logout)는 호출하지 않는다. 이미 발급된 액세스 토큰은
 * 어차피 만료까지 유효하고, 지금은 브라우저에서 토큰을 꺼낼 수단이 없으므로
 * 쿠키 삭제로 충분하다. 기기 전체 로그아웃이 필요해지면 그때 추가한다.
 */
export async function POST() {
  const response = NextResponse.json({ ok: true });
  clearSession(response.cookies);
  return response;
}
