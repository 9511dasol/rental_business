import "server-only";

import { redirect } from "next/navigation";

import { serverEnv } from "@/lib/server/env";
import { getAccessToken } from "@/lib/server/session";

/**
 * 서버 컴포넌트에서 FastAPI를 호출한다.
 *
 * 라우트 핸들러(/api/backend/...)를 거치지 않고 백엔드에 직접 붙는다.
 * Next.js 공식 지침이 그렇다 — 서버 컴포넌트가 자기 앱의 라우트 핸들러를
 * fetch 하면 왕복이 한 번 더 생기고, 프리렌더 중에는 받아줄 서버가 없어 빌드가 깨진다.
 * 브라우저에서 호출해야 하는 경우에만 /api/backend 프록시를 쓴다.
 */

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

interface ApiOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
}

export async function apiFetch<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const token = await getAccessToken();
  if (!token) redirect("/login");

  const { body, headers, ...rest } = options;

  const response = await fetch(`${serverEnv.backendUrl}${path}`, {
    ...rest,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    // 전부 사용자별 데이터다. 캐시하지 않는다(D-023).
    cache: "no-store",
  });

  if (response.status === 401) {
    // proxy.ts 가 갱신에 실패했거나 토큰이 폐기된 경우다.
    redirect("/login");
  }

  if (!response.ok) {
    const detail = await response
      .json()
      .then((payload) => payload?.detail)
      .catch(() => null);
    throw new ApiError(
      typeof detail === "string" ? detail : `요청이 실패했습니다 (${response.status})`,
      response.status,
    );
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
