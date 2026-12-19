# 빌라매니저 (가칭)

임대사업자용 부동산 관리 웹앱. 기획 기준 문서는 [rental-business-plan.md](rental-business-plan.md)이며,
설계 변경은 새 파일을 만들지 않고 그 문서를 갱신한다.

## 구조

```text
rental business/
├─ rental-business-plan.md     기획 기준 문서 (단일 원본)
├─ package.json                npm workspaces 루트
└─ apps/
   ├─ back/                    FastAPI 백엔드 (uv)
   │  ├─ app/
   │  │  ├─ main.py            FastAPI 진입점
   │  │  ├─ core/              설정 · DB 세션 · JWT 검증
   │  │  ├─ models/            SQLAlchemy 모델 (스키마의 단일 원본)
   │  │  ├─ routers/           API 라우터 (§9 4번 단계)
   │  │  └─ schemas/           Pydantic 입출력 스키마 (§9 4번 단계)
   │  ├─ alembic/              마이그레이션
   │  ├─ scripts/dump_ddl.py   모델 -> DDL 출력 (DB 불필요)
   │  └─ tests/
   └─ front/                   Next.js 16 프론트엔드
      ├─ app/                  (auth)/login · (app)/* — 기획서 §7.1 라우트
      ├─ components/           layout · shared · ui(shadcn)
      └─ lib/
         ├─ types.ts           API 응답 타입 (백엔드 모델과 1:1)
         └─ mock/              더미 데이터 — §9 6번 단계에서 삭제
```

데이터 흐름은 **Next.js → FastAPI → Supabase** 한 방향이다. 프론트엔드가 Supabase에
직접 접근하지 않는다. 일할 계산·연체 판정·배분 같은 금액 규칙(기획서 §3.1)이
한 곳에만 존재하게 하기 위해서다.

## 사전 준비

| 도구 | 용도 | 확인 |
| --- | --- | --- |
| Python 3.14 | 백엔드 | `py --version` |
| uv | Python 패키지 관리 | `uv --version` |
| Node 20.9+ | 프론트엔드 | `node --version` |
| Supabase 프로젝트 | DB + 인증 | supabase.com |

Docker와 로컬 PostgreSQL은 쓰지 않는다. DB는 Supabase 호스팅을 직접 사용한다.

## 실행

로그인이 걸려 있으므로 **백엔드를 먼저 띄워야** 프론트엔드가 동작한다.

```powershell
# 터미널 1 — 백엔드
cd apps\back
Copy-Item .env.example .env     # 값을 채운다
uv sync
uv run fastapi dev app\main.py  # http://127.0.0.1:8000/docs

# 터미널 2 — 프론트엔드
Copy-Item apps\front\.env.local.example apps\front\.env.local   # 값을 채운다
npm install
npm run dev                     # http://localhost:3000
```

로그인은 BFF 구조다. 비밀번호는 브라우저 → Next.js 라우트 핸들러 → Supabase로만
흐르고, 돌아온 토큰은 `httpOnly` 쿠키에만 담긴다. 브라우저 JS는 토큰을 볼 수 없다.

`/me`를 제외한 화면 데이터는 아직 `lib/mock/api.ts`의 더미다. 그 파일 내부만
`fetch`로 바꾸면 화면은 그대로 둘 수 있다(§9 6번 단계).

## 검증

```powershell
cd apps\back
uv run pytest                          # 모델-마이그레이션 일치 (DB 불필요)
uv run python scripts\smoke_test.py    # 실제 API 관통 (서버가 떠 있어야 함)

# 로그인 플로우 (백엔드와 프론트엔드가 모두 떠 있어야 함)
node apps\front\scripts\auth-smoke.mjs
```

스모크 테스트는 건물 → 호실 → 임차인 → 계약을 실제로 만들고, 호수 중복·이력
보존·청구 자동 생성·부분 납부·배분 취소·소유자 격리를 확인한 뒤 전부 지운다.
반복 실행해도 데이터가 쌓이지 않는다. 수납 기록은 API로 지울 수 없게 되어 있어서
(이력 보존) 테스트가 만든 수납만 정리 단계에서 DB에 직접 지운다.

`uv run pytest`의 금액 규칙 테스트(`tests/test_billing_rules.py`)는 DB 없이 돈다.
일할 계산·납기 보정·청구 상태 규칙을 바꾸면 기획서 §3.1과 이 테스트를 함께 고친다.

소유자 격리(§9 검증 시나리오 8)를 제대로 보려면 Supabase에 테스트 계정을 하나
더 만들고 `.env`에 `DEV_TEST_EMAIL_2` / `DEV_TEST_PASSWORD_2`를 넣는다. 없으면
해당 항목은 건너뛴다.

## 마이그레이션

```powershell
cd apps\back

uv run alembic upgrade head              # 적용
uv run alembic upgrade head --sql        # DB 없이 SQL만 확인
uv run alembic revision --autogenerate -m "설명"   # 모델 변경 후
uv run pytest                            # 스키마-모델 일치 검증
```

`alembic revision --autogenerate`를 돌리기 전에 **반드시** 생성된 파일을 열어
확인한다. `alembic/env.py`가 Supabase 소유 스키마(`auth`, `storage`, …)를
걸러내지만, 예상치 못한 `drop_table`이 섞여 있으면 인증 테이블이 날아간다.

## Supabase 쪽 설정

마이그레이션이 처리하지 않는, 대시보드에서 해야 하는 작업:

1. **Data API 끄기** — Project Settings > API. 프론트엔드가 Supabase에 직접
   접근하지 않으므로 REST/GraphQL 엔드포인트를 열어둘 이유가 없다. RLS보다
   강한 차단이다. (백엔드는 RLS를 우회하는 역할로 접속하므로 RLS만으로는
   백엔드 경로를 막지 못한다)
2. **JWT 서명키를 비대칭(ES256)으로 전환** — Project Settings > Auth > JWT Keys.
   레거시 공유 HS256 시크릿은 2026년 말 폐기 예정이고, 백엔드는 JWKS로만 검증한다.
3. **연결 문자열은 Shared Pooler의 Session mode(5432)** 를 쓴다. Direct
   connection은 IPv4 애드온 없이는 IPv6 전용이라 일반 회선에서 접속되지 않는다.

## 알아둘 것

- `alembic.ini`는 **ASCII만** 쓴다. Alembic이 locale 인코딩으로 읽어서, 한글이
  들어가면 한국어 Windows에서 모든 alembic 명령이 `UnicodeDecodeError`로 죽는다.
- `app/models`가 스키마의 단일 원본이다. 모델을 고치면 `uv run pytest`가
  마이그레이션과의 불일치를 잡는다.
- 금액은 전부 정수 원 단위(`BIGINT`)다. 부동소수점을 쓰지 않는다.
