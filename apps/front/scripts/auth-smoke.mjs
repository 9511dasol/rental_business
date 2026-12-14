/**
 * 로그인 플로우 스모크 테스트.
 *
 *   # 터미널 1: FastAPI
 *   cd apps\back && uv run fastapi dev app\main.py
 *   # 터미널 2: Next.js
 *   npm run dev
 *   # 터미널 3
 *   node apps/front/scripts/auth-smoke.mjs
 *
 * 테스트 계정 자격증명은 apps/back/.env 한 곳에만 둔다(스모크 테스트와 공유).
 * 비밀번호와 토큰은 출력하지 않는다.
 */

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const FRONT_ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const BACK_ENV = join(FRONT_ROOT, "..", "back", ".env");
const BASE = process.env.FRONT_URL ?? "http://localhost:3000";

let passed = 0;
let failed = 0;

function check(label, ok, detail = "") {
  if (ok) {
    passed += 1;
    console.log(`  [OK]   ${label}`);
  } else {
    failed += 1;
    console.log(`  [FAIL] ${label}${detail ? ` -- ${detail}` : ""}`);
  }
  return ok;
}

/** 아주 단순한 .env 파서. 따옴표나 여러 줄 값은 쓰지 않는 전제다. */
function readEnv(path) {
  const out = {};
  for (const line of readFileSync(path, "utf8").split("\n")) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const index = trimmed.indexOf("=");
    if (index === -1) continue;
    out[trimmed.slice(0, index).trim()] = trimmed.slice(index + 1).trim();
  }
  return out;
}

/** Set-Cookie 들을 다음 요청에 쓸 Cookie 헤더로 만든다. (fetch 는 쿠키를 관리하지 않는다) */
function toCookieHeader(setCookies) {
  return setCookies
    .map((raw) => raw.split(";")[0])
    .filter((pair) => !pair.endsWith("="))
    .join("; ");
}

async function main() {
  let env;
  try {
    env = readEnv(BACK_ENV);
  } catch {
    console.error(`apps/back/.env 를 읽을 수 없습니다: ${BACK_ENV}`);
    return 1;
  }

  const email = env.DEV_TEST_EMAIL;
  const password = env.DEV_TEST_PASSWORD;
  if (!email || !password) {
    console.error("apps/back/.env 에 DEV_TEST_EMAIL / DEV_TEST_PASSWORD 가 없습니다.");
    return 1;
  }

  console.log("\n[1] 로그인 전");
  let response = await fetch(`${BASE}/dashboard`, { redirect: "manual" });
  check(
    "미인증 /dashboard 가 /login 으로 리다이렉트",
    response.status === 307 && (response.headers.get("location") ?? "").includes("/login"),
    `status=${response.status}`,
  );
  response = await fetch(`${BASE}/api/backend/me`, { redirect: "manual" });
  check("미인증 /api/backend/me 가 401 (리다이렉트 아님)", response.status === 401, `status=${response.status}`);

  console.log("\n[2] 로그인");
  response = await fetch(`${BASE}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!check("POST /api/auth/login 이 200", response.ok, `status=${response.status}`)) {
    console.log(`         ${JSON.stringify(await response.json().catch(() => ({})))}`);
    return 1;
  }

  const setCookies = response.headers.getSetCookie();
  const access = setCookies.find((c) => c.startsWith("vm_at="));
  const refresh = setCookies.find((c) => c.startsWith("vm_rt="));
  check("액세스 토큰 쿠키(vm_at)가 내려온다", Boolean(access));
  check("리프레시 토큰 쿠키(vm_rt)가 내려온다", Boolean(refresh));
  // 이게 BFF 를 택한 이유다. JS 가 토큰을 읽을 수 없어야 한다.
  check("vm_at 이 HttpOnly", /httponly/i.test(access ?? ""), access?.replace(/=[^;]+/, "=***"));
  check("vm_rt 이 HttpOnly", /httponly/i.test(refresh ?? ""));
  check("vm_at 이 SameSite=Lax", /samesite=lax/i.test(access ?? ""));

  const cookie = toCookieHeader(setCookies);

  console.log("\n[3] 로그인 후");
  response = await fetch(`${BASE}/dashboard`, { headers: { cookie }, redirect: "manual" });
  check("/dashboard 가 200", response.status === 200, `status=${response.status}`);

  response = await fetch(`${BASE}/api/backend/me`, { headers: { cookie } });
  const me = await response.json().catch(() => ({}));
  check("/api/backend/me 가 200", response.status === 200, `status=${response.status}`);
  check("응답에 내 profiles.id 가 있다", typeof me.id === "string" && me.id.length === 36);
  check("응답의 이메일이 로그인한 계정과 같다", me.email === email, `email=${me.email}`);

  response = await fetch(`${BASE}/api/backend/buildings`, { headers: { cookie } });
  check("프록시로 /buildings 조회가 200", response.status === 200, `status=${response.status}`);

  console.log("\n[4] 로그아웃");
  response = await fetch(`${BASE}/api/auth/logout`, { method: "POST", headers: { cookie } });
  check("POST /api/auth/logout 이 200", response.ok, `status=${response.status}`);
  const cleared = toCookieHeader(response.headers.getSetCookie());
  check("쿠키가 비워진다", cleared === "", `남은 쿠키=${cleared}`);

  response = await fetch(`${BASE}/dashboard`, {
    headers: { cookie: cleared },
    redirect: "manual",
  });
  check("로그아웃 후 /dashboard 가 다시 리다이렉트", response.status === 307, `status=${response.status}`);

  console.log(`\n${"=".repeat(52)}`);
  console.log(`통과 ${passed} / 실패 ${failed}`);
  return failed ? 1 : 0;
}

main().then(
  (code) => process.exit(code),
  (error) => {
    console.error(`\n실행 실패: ${error.message}`);
    console.error(`Next.js 개발 서버(${BASE})와 FastAPI 가 떠 있는지 확인하세요.`);
    process.exit(1);
  },
);
