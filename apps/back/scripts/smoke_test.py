"""API 스모크 테스트. 실제 Supabase와 로컬 FastAPI를 붙여 업무 흐름을 관통한다.

    # 터미널 1
    uv run fastapi dev app/main.py
    # 터미널 2
    uv run python scripts/smoke_test.py

기획서 §5.4의 신규 입주 흐름(건물 → 호실 → 임차인 → 계약)과 §8.3의 보존·중복
규칙, §9 검증 시나리오 8(소유자 격리)을 확인한다.

만든 데이터는 끝에 전부 지운다. 비밀번호와 토큰은 출력하지 않는다.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _auth import AuthError, fetch_token, has_second_account  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"

passed = 0
failed = 0


def check(label: str, ok: bool, detail: str = "") -> bool:
    global passed, failed
    if ok:
        passed += 1
        print(f"  [OK]   {label}")
    else:
        failed += 1
        print(f"  [FAIL] {label}" + (f" -- {detail}" if detail else ""))
    return ok


def call(method: str, path: str, token: str, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    """API를 호출하고 (상태코드, 본문)을 돌려준다. 4xx/5xx도 예외로 올리지 않는다."""
    request = urllib.request.Request(
        f"{BASE_URL}{path}",
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        data=json.dumps(body).encode() if body is not None else None,
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw.decode(errors="replace")
    except urllib.error.URLError as exc:
        print(f"\n서버에 접속할 수 없습니다 ({BASE_URL}): {exc.reason}")
        print("다른 터미널에서 `uv run fastapi dev app/main.py` 를 띄웠는지 확인하세요.")
        raise SystemExit(1) from exc


def main() -> int:
    try:
        token = fetch_token()
    except AuthError as exc:
        print(exc, file=sys.stderr)
        return 1

    created: dict[str, str] = {}
    label = f"T{uuid.uuid4().hex[:4]}"

    print("\n[1] 인증과 프로필 (마이그레이션 0001의 auth.users 트리거)")
    status, me = call("GET", "/me", token)
    check("GET /me 가 200", status == 200, f"status={status}, body={me}")
    if status != 200:
        print("\n  가입 트리거(on_auth_user_created)가 profiles 행을 만들지 못했을 수 있습니다.")
        return 1
    my_id = me["id"]

    print("\n[2] 건물 생성과 유형 필터 (§5.2)")
    # owner_id 를 일부러 섞어 보낸다. 토큰의 주인이 아닌 값은 무시되어야 한다.
    status, building = call(
        "POST",
        "/buildings",
        token,
        {
            "type": "VILLA",
            "name": f"스모크빌라 {label}",
            "address": "서울 도봉구 테스트로 1",
            "built_year": 2015,
            "owner_id": str(uuid.uuid4()),
        },
    )
    if not check("POST /buildings 가 201", status == 201, f"status={status}, body={building}"):
        return 1
    created["building"] = building["id"]

    status, mine = call("GET", "/buildings?type=VILLA", token)
    check(
        "VILLA 목록에 방금 만든 건물이 있다 (본문의 owner_id는 무시됨)",
        status == 200 and any(b["id"] == created["building"] for b in mine),
    )
    status, others = call("GET", "/buildings?type=OFFICETEL", token)
    check(
        "OFFICETEL 목록에는 없다",
        status == 200 and all(b["id"] != created["building"] for b in others),
    )
    row = next((b for b in mine if b["id"] == created["building"]), {})
    check("새 건물의 호실 수가 0", row.get("unit_count") == 0, f"row={row}")

    print("\n[3] 호실 생성과 호수 중복 (§8.3)")
    status, unit = call(
        "POST",
        f"/buildings/{created['building']}/units",
        token,
        {"label": "101", "floor": 1, "area_m2": "42.90"},
    )
    if not check("POST .../units 가 201", status == 201, f"status={status}, body={unit}"):
        return 1
    created["unit"] = unit["id"]

    status, dup = call("POST", f"/buildings/{created['building']}/units", token, {"label": "101"})
    check("같은 호수를 또 만들면 409", status == 409, f"status={status}, body={dup}")

    print("\n[4] 임차인과 계약 (§5.4 신규 입주 흐름)")
    status, tenant = call("POST", "/tenants", token, {"name": f"홍길동 {label}"})
    if not check("POST /tenants 가 201", status == 201, f"status={status}"):
        return 1
    created["tenant"] = tenant["id"]

    status, lease = call(
        "POST",
        "/leases",
        token,
        {
            "unit_id": created["unit"],
            "tenant_id": created["tenant"],
            "deposit": 20_000_000,
            "monthly_rent": 600_000,
            "maintenance_fee": 60_000,
            "start_date": "2026-01-10",
            "end_date": "2028-01-09",
            "payment_day": 10,
        },
    )
    if not check("POST /leases 가 201", status == 201, f"status={status}, body={lease}"):
        return 1
    created["lease"] = lease["id"]

    status, bad = call(
        "POST",
        "/leases",
        token,
        {
            "unit_id": created["unit"],
            "tenant_id": created["tenant"],
            "deposit": 0,
            "monthly_rent": 0,
            "maintenance_fee": 0,
            "start_date": "2028-01-09",
            "end_date": "2026-01-10",
            "payment_day": 10,
        },
    )
    check("종료일이 시작일보다 빠르면 422", status == 422, f"status={status}")

    status, mine = call("GET", "/buildings?type=VILLA", token)
    row = next((b for b in mine if b["id"] == created["building"]), {})
    check(
        "건물 집계가 호실 1 / 입주 1 / 공실 0",
        (row.get("unit_count"), row.get("occupied_count"), row.get("vacant_count")) == (1, 1, 0),
        f"row={row}",
    )

    print("\n[5] 이력 보존 (§8.3) — 계약이 걸린 건물·호실은 삭제되지 않는다")
    status, _ = call("DELETE", f"/buildings/{created['building']}", token)
    check("계약 있는 건물 삭제가 409", status == 409, f"status={status}")
    status, _ = call("DELETE", f"/units/{created['unit']}", token)
    check("계약 있는 호실 삭제가 409", status == 409, f"status={status}")
    status, _ = call("DELETE", f"/tenants/{created['tenant']}", token)
    check("계약 있는 임차인 삭제가 409", status == 409, f"status={status}")

    print("\n[6] 소유자 격리 (§9 검증 시나리오 8)")
    status, _ = call("GET", f"/buildings/{uuid.uuid4()}", token)
    check("없는 건물 ID 조회가 404", status == 404, f"status={status}")

    if has_second_account():
        try:
            other_token = fetch_token("DEV_TEST_EMAIL_2", "DEV_TEST_PASSWORD_2")
        except AuthError as exc:
            print(f"  [SKIP] 두 번째 계정 로그인 실패: {exc}")
        else:
            status, _ = call("GET", f"/buildings/{created['building']}", other_token)
            check(
                "다른 소유자가 내 건물을 조회하면 404 (403이 아니다)",
                status == 404,
                f"status={status}",
            )
            status, _ = call("GET", f"/units/{created['unit']}", other_token)
            check("다른 소유자가 내 호실을 조회하면 404", status == 404, f"status={status}")
            status, lst = call("GET", "/buildings", other_token)
            check(
                "다른 소유자의 목록에 내 건물이 없다",
                status == 200 and all(b["id"] != created["building"] for b in lst),
            )
    else:
        print("  [SKIP] 다른 소유자 테스트 — .env에 DEV_TEST_EMAIL_2 / DEV_TEST_PASSWORD_2 를")
        print("         넣고 Supabase에 두 번째 테스트 계정을 만들면 실행됩니다.")

    print("\n[7] 정리 — 만든 데이터를 역순으로 삭제")
    for name, path in [
        ("lease", f"/leases/{created.get('lease')}"),
        ("unit", f"/units/{created.get('unit')}"),
        ("tenant", f"/tenants/{created.get('tenant')}"),
        ("building", f"/buildings/{created.get('building')}"),
    ]:
        if name not in created:
            continue
        status, _ = call("DELETE", path, token)
        check(f"{name} 삭제가 204", status == 204, f"status={status}")

    print(f"\n{'=' * 52}")
    print(f"통과 {passed} / 실패 {failed}   (내 user id: {my_id[:8]}...)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
