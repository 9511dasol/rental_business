import "server-only";

import { cookies } from "next/headers";

import type { Session } from "@/lib/server/supabase-auth";

/**
 * 세션 쿠키.
 *
 * httpOnly 라서 브라우저 JS가 읽을 수 없다. XSS가 나더라도 토큰을 훔쳐갈 수 없고,
 * 토큰을 다루는 코드가 서버 한 곳에만 있게 된다.
 *
 * 주의: 서버 컴포넌트에서는 쿠키를 '읽을' 수만 있다. 쓰기는 라우트 핸들러,
 * 서버 액션, proxy.ts 에서만 가능하다. 그래서 토큰 갱신은 proxy.ts 가 맡는다.
 */

export const ACCESS_COOKIE = "vm_at";
export const REFRESH_COOKIE = "vm_rt";

/** 만료 이 시간 전부터는 미리 갱신한다. 요청 처리 중에 만료되는 것을 피한다. */
export const REFRESH_MARGIN_SECONDS = 120;

export const COOKIE_OPTIONS = {
  httpOnly: true,
  sameSite: "lax" as const,
  path: "/",
  secure: process.env.NODE_ENV === "production",
};

/** 액세스 토큰 수명에 맞춘다. 갱신은 refresh 토큰이 담당한다. */
const ACCESS_MAX_AGE = 60 * 60;
/** Supabase refresh 토큰 수명에 맞춘 넉넉한 값. */
const REFRESH_MAX_AGE = 60 * 60 * 24 * 30;

export interface CookieWriter {
  set(name: string, value: string, options: Record<string, unknown>): unknown;
  delete(name: string): unknown;
}

export function writeSession(store: CookieWriter, session: Session): void {
  store.set(ACCESS_COOKIE, session.access_token, {
    ...COOKIE_OPTIONS,
    maxAge: ACCESS_MAX_AGE,
  });
  store.set(REFRESH_COOKIE, session.refresh_token, {
    ...COOKIE_OPTIONS,
    maxAge: REFRESH_MAX_AGE,
  });
}

export function clearSession(store: CookieWriter): void {
  store.delete(ACCESS_COOKIE);
  store.delete(REFRESH_COOKIE);
}

/**
 * JWT의 exp 클레임을 읽는다. **서명을 검증하지 않는다.**
 *
 * 우리가 직접 심은 httpOnly 쿠키라 위조 가능성을 여기서 따질 필요가 없고,
 * 진짜 검증은 백엔드가 JWKS로 한다(apps/back/app/core/security.py).
 * 여기서는 "갱신할 때가 됐는가"만 판단한다.
 */
export function readExpiry(token: string): number | null {
  const [, payload] = token.split(".");
  if (!payload) return null;
  try {
    const json = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
    return typeof json.exp === "number" ? json.exp : null;
  } catch {
    return null;
  }
}

export function needsRefresh(token: string): boolean {
  const exp = readExpiry(token);
  if (exp === null) return true;
  return exp - Math.floor(Date.now() / 1000) <= REFRESH_MARGIN_SECONDS;
}

/** 서버 컴포넌트에서 현재 액세스 토큰을 읽는다. 갱신은 하지 않는다(쿠키를 쓸 수 없다). */
export async function getAccessToken(): Promise<string | null> {
  const store = await cookies();
  return store.get(ACCESS_COOKIE)?.value ?? null;
}
