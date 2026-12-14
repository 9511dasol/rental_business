import path from "node:path";

import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // 모노레포 루트. 이걸 지정하지 않으면 빌드 산출물 추적이 apps/front 밖을 보지
  // 못해 워크스페이스에서 끌어온 파일이 누락된다.
  outputFileTracingRoot: path.join(__dirname, "../../"),

  // 루트는 대시보드로 보낸다. 페이지 안에서 redirect()를 호출하면 프리렌더
  // 검증과 충돌하므로 설정 레벨에서 처리한다.
  async redirects() {
    return [{ source: "/", destination: "/dashboard", permanent: false }];
  },

  // Cache Components는 켜지 않는다(create-next-app 기본값에서 되돌렸다).
  //
  // 이 앱은 모든 화면이 로그인한 사용자 기준 데이터라 캐시할 대상이 사실상 없다.
  // 켜 두면 params를 읽는 라우트마다 `export const instant = false`를 붙여야 하는데
  // (레이아웃에 선언해도 네비게이션 경로에는 전파되지 않는다) 얻는 것이 없다.
  // 공개 캐시가 필요한 화면이 생기면 그때 다시 검토한다.
  //   참고: Next 17에서 기본값이 될 예정이다.
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
