import { NextResponse } from "next/server";

import { writeSession } from "@/lib/server/session";
import { AuthError, signInWithPassword } from "@/lib/server/supabase-auth";

/**
 * 로그인. 비밀번호는 여기까지만 오고 Supabase로 넘어간다.
 * 브라우저에는 토큰 대신 httpOnly 쿠키만 돌아간다.
 */
export async function POST(request: Request) {
  let email: unknown;
  let password: unknown;

  try {
    ({ email, password } = await request.json());
  } catch {
    return NextResponse.json({ error: "잘못된 요청입니다." }, { status: 400 });
  }

  if (typeof email !== "string" || typeof password !== "string" || !email || !password) {
    return NextResponse.json(
      { error: "이메일과 비밀번호를 모두 입력하세요." },
      { status: 400 },
    );
  }

  try {
    const session = await signInWithPassword(email, password);
    const response = NextResponse.json({ ok: true });
    writeSession(response.cookies, session);
    return response;
  } catch (error) {
    if (error instanceof AuthError) {
      return NextResponse.json({ error: error.message }, { status: error.status });
    }
    return NextResponse.json(
      { error: "로그인 서버에 연결할 수 없습니다." },
      { status: 502 },
    );
  }
}
