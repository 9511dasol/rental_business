import "server-only";

import { serverEnv } from "@/lib/server/env";

/**
 * Supabase Auth(GoTrue) 호출. 서버에서만 실행된다.
 *
 * 비밀번호는 브라우저 -> Next.js 라우트 핸들러 -> Supabase 로만 흐르고,
 * 돌아온 토큰도 httpOnly 쿠키에만 담긴다. 브라우저 JS는 토큰을 볼 수 없다.
 */

export interface Session {
  access_token: string;
  refresh_token: string;
  /** Unix epoch seconds */
  expires_at: number;
}

export class AuthError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function post(path: string, body: unknown): Promise<Session> {
  const response = await fetch(`${serverEnv.supabaseAuthUrl}${path}`, {
    method: "POST",
    headers: {
      apikey: serverEnv.supabaseAnonKey,
      Authorization: `Bearer ${serverEnv.supabaseAnonKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
    cache: "no-store",
  });

  const payload = await response.json().catch(() => ({}));

  if (!response.ok) {
    // Supabase의 원문 메시지를 그대로 노출하지 않는다. 계정 존재 여부 같은 정보가
    // 새어나갈 수 있다. 로그인 화면에서는 어느 쪽이 틀렸는지 구분해주지 않는 편이 낫다.
    throw new AuthError(
      response.status === 400
        ? "이메일 또는 비밀번호가 올바르지 않습니다."
        : "로그인 처리 중 문제가 발생했습니다.",
      response.status,
    );
  }

  if (!payload.access_token || !payload.refresh_token) {
    throw new AuthError("Supabase 응답에 토큰이 없습니다.", 502);
  }

  return {
    access_token: payload.access_token,
    refresh_token: payload.refresh_token,
    // expires_at 이 없으면 expires_in 으로 만든다.
    expires_at:
      payload.expires_at ?? Math.floor(Date.now() / 1000) + (payload.expires_in ?? 3600),
  };
}

export function signInWithPassword(email: string, password: string): Promise<Session> {
  return post("/token?grant_type=password", { email, password });
}

export function refreshSession(refreshToken: string): Promise<Session> {
  return post("/token?grant_type=refresh_token", { refresh_token: refreshToken });
}
