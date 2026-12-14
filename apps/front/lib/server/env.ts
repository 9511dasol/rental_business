import "server-only";

/**
 * 서버 전용 환경변수.
 *
 * NEXT_PUBLIC_ 접두사를 쓰지 않는다. BFF 구조라 브라우저는 Supabase에 직접
 * 접근하지 않으므로 anon 키조차 번들에 넣을 이유가 없다(기획서 D-016).
 * 'server-only' import가 클라이언트 번들에 섞여 들어가는 것을 빌드 시점에 막는다.
 */
function required(name: string): string {
  const value = process.env[name];
  if (!value) {
    throw new Error(
      `환경변수 ${name} 가 없습니다. apps/front/.env.local 을 확인하세요 (.env.local.example 참조).`,
    );
  }
  return value;
}

export const serverEnv = {
  get supabaseProjectRef() {
    return required("SUPABASE_PROJECT_REF");
  },
  get supabaseAnonKey() {
    return required("SUPABASE_ANON_KEY");
  },
  get backendUrl() {
    return process.env.BACKEND_API_URL ?? "http://127.0.0.1:8000";
  },
  get supabaseAuthUrl() {
    return `https://${required("SUPABASE_PROJECT_REF")}.supabase.co/auth/v1`;
  },
};
