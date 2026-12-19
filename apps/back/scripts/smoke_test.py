"""API 스모크 테스트. 실제 Supabase와 로컬 FastAPI를 붙여 업무 흐름을 관통한다.

    # 터미널 1
    uv run fastapi dev app/main.py
    # 터미널 2
    uv run python scripts/smoke_test.py

기획서 §5.4의 신규 입주 흐름(건물 → 호실 → 임차인 → 계약)과 §8.3의 보존·중복
규칙, §3.1의 청구 자동 생성·부분 납부·배분 취소(§9 검증 시나리오 2·3·4·6),
§9 검증 시나리오 8(소유자 격리)을 확인한다.

만든 데이터는 끝에 전부 지운다. 비밀번호와 토큰은 출력하지 않는다.

수납 기록은 API로 지울 수 없다(이력 보존, §8.3). 그래서 정리 단계에서만 테스트가 만든
수납을 DB에서 직접 지운다. 그러려면 .env 의 DATABASE_URL 이 필요하다.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
# 정리 단계에서 app 패키지(DB 세션)를 쓴다.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _auth import AuthError, fetch_token, has_second_account  # noqa: E402

# 8000번이 다른 프로그램에 잡혀 있으면 SMOKE_BASE_URL 로 바꾼다.
BASE_URL = os.environ.get("SMOKE_BASE_URL", "http://127.0.0.1:8000")
BUSINESS_TZ = ZoneInfo("Asia/Seoul")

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

    # 실행하는 날과 무관하게 이번 달 전체가 계약 기간 안에 들도록 상대 날짜로 잡는다.
    # 시작일이 과거라도 청구는 '앱에 등록한 달'부터 생긴다(§3.1.1).
    today = datetime.now(BUSINESS_TZ).date()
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
            "start_date": (today - timedelta(days=400)).isoformat(),
            "end_date": (today + timedelta(days=400)).isoformat(),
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

    receipts: list[str] = []
    charges = billing_flow(token, created["lease"], today, receipts)
    commercial_and_jeonse_flow(token, my_id, today, label)

    print("\n[8] 소유자 격리 (§9 검증 시나리오 8)")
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
            if charges and receipts:
                isolation_billing(other_token, charges, receipts)
    else:
        print("  [SKIP] 다른 소유자 테스트 — .env에 DEV_TEST_EMAIL_2 / DEV_TEST_PASSWORD_2 를")
        print("         넣고 Supabase에 두 번째 테스트 계정을 만들면 실행됩니다.")

    print("\n[9] 정리 — 만든 데이터를 역순으로 삭제")
    if receipts:
        status, _ = call("DELETE", f"/leases/{created['lease']}", token)
        check("수납 이력이 있는 계약 삭제가 409", status == 409, f"status={status}")
        purge_receipts(my_id, receipts)
        print(f"  [DB]   테스트 수납 {len(receipts)}건을 직접 삭제 (배분은 CASCADE)")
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


def billing_flow(
    token: str, lease_id: str, today: date, receipts: list[str]
) -> dict[str, str] | None:
    """청구 자동 생성부터 배분 취소까지. 만든 수납 ID는 receipts 에 쌓는다."""
    month = today.strftime("%Y-%m")
    due = date(today.year, today.month, 10)
    expect_overdue = today > due

    print("\n[6] 청구 자동 생성 (§3.1.1)")
    status, rows = call("GET", f"/charges?lease_id={lease_id}", token)
    if not check("GET /charges 가 200", status == 200, f"status={status}, body={rows}"):
        return None
    by_type = {c["type"]: c for c in rows}
    check(
        "이번 달 월세·관리비가 각각 1건",
        len(rows) == 2 and set(by_type) == {"RENT", "MAINTENANCE"},
        f"rows={[(c['billing_month'], c['type']) for c in rows]}",
    )
    if set(by_type) != {"RENT", "MAINTENANCE"}:
        return None
    rent, maint = by_type["RENT"], by_type["MAINTENANCE"]
    check(
        "월세 600,000 / 관리비 60,000, 일할 아님",
        (rent["amount"], maint["amount"], rent["is_prorated"]) == (600_000, 60_000, False),
        f"rent={rent}",
    )
    check(
        f"청구 월 {month}, 납기 {due.isoformat()}",
        rent["billing_month"] == month and rent["due_date"] == due.isoformat(),
        f"rent={rent}",
    )
    check(
        f"배분 전 상태가 SCHEDULED, 연체={expect_overdue}",
        (rent["state"], rent["overdue"]) == ("SCHEDULED", expect_overdue),
        f"rent={rent}",
    )
    check("목록에 건물·호실·임차인 이름이 실린다", bool(rent["unit_label"] and rent["tenant_name"]))

    status, again = call("GET", f"/charges?lease_id={lease_id}", token)
    check("다시 조회해도 2건 그대로 (멱등)", status == 200 and len(again) == 2, f"n={len(again)}")

    ids = {"rent": rent["id"], "maint": maint["id"]}
    received_at = datetime.now(BUSINESS_TZ).replace(microsecond=0).isoformat()

    def charge(key: str) -> dict:
        _, body = call("GET", f"/charges/{ids[key]}", token)
        return body or {}

    print("\n[7] 수납과 배분 (§3.1.3, §9 검증 시나리오 3·4·6)")
    status, r1 = call(
        "POST",
        "/receipts",
        token,
        {
            "received_at": received_at,
            "amount": 300_000,
            "payer_name": "홍길동",
            "allocations": [{"charge_id": ids["rent"], "amount": 300_000}],
        },
    )
    if not check("입금 기록 + 배분이 201", status == 201, f"status={status}, body={r1}"):
        return ids
    receipts.append(r1["id"])
    c = charge("rent")
    check(
        "월세가 부분 납부, 잔액 300,000",
        (c.get("state"), c.get("balance")) == ("PARTIAL", 300_000),
        f"charge={c}",
    )

    status, r2 = call(
        "POST",
        "/receipts",
        token,
        {
            "received_at": received_at,
            "amount": 400_000,
            "allocations": [
                {"charge_id": ids["rent"], "amount": 300_000},
                {"charge_id": ids["maint"], "amount": 60_000},
            ],
        },
    )
    if not check("한 입금을 월세·관리비로 나눠 배분", status == 201, f"status={status}, body={r2}"):
        return ids
    receipts.append(r2["id"])
    check("남은 40,000원은 미배분", r2["unallocated_amount"] == 40_000, f"receipt={r2}")
    check("월세가 완료", charge("rent").get("state") == "PAID")
    check("관리비가 완료", charge("maint").get("state") == "PAID")

    status, _ = call(
        "POST",
        f"/receipts/{r2['id']}/allocations",
        token,
        [{"charge_id": ids["rent"], "amount": 1}],
    )
    check("완납된 청구에 더 배분하면 409", status == 409, f"status={status}")

    status, _ = call(
        "POST",
        "/receipts",
        token,
        {
            "received_at": received_at,
            "amount": 1_000,
            "allocations": [{"charge_id": ids["rent"], "amount": 5_000}],
        },
    )
    check("입금액보다 많이 배분하면 409", status == 409, f"status={status}")
    status, listed = call("GET", "/receipts", token)
    check(
        "실패한 입금은 기록되지 않는다 (트랜잭션 롤백)",
        status == 200 and not any(r["amount"] == 1_000 and r["id"] not in receipts for r in listed),
    )

    status, _ = call(
        "POST",
        f"/receipts/{r2['id']}/allocations",
        token,
        [
            {"charge_id": ids["maint"], "amount": 1},
            {"charge_id": ids["maint"], "amount": 1},
        ],
    )
    check("같은 청구를 두 줄로 보내면 422", status == 422, f"status={status}")

    status, _ = call("PATCH", f"/charges/{ids['rent']}", token, {"amount": 500_000})
    check("배분액보다 낮게 금액을 고치면 409", status == 409, f"status={status}")
    status, _ = call("POST", f"/charges/{ids['rent']}/cancel", token, {"reason": "테스트"})
    check("배분이 남은 청구 취소는 409", status == 409, f"status={status}")

    first_allocation = r1["allocations"][0]["id"]
    status, rev = call(
        "POST", f"/allocations/{first_allocation}/reverse", token, {"reason": "잘못 배분"}
    )
    check("배분 취소가 200", status == 200 and rev.get("reversed_at"), f"status={status}")
    c = charge("rent")
    check(
        "취소 즉시 잔액 복구 (부분 납부, 잔액 300,000)",
        (c.get("state"), c.get("balance")) == ("PARTIAL", 300_000),
        f"charge={c}",
    )
    status, _ = call("POST", f"/allocations/{first_allocation}/reverse", token, {"reason": "다시"})
    check("이미 취소된 배분을 또 취소하면 409", status == 409, f"status={status}")

    status, voided = call("POST", f"/receipts/{r2['id']}/void", token, {"reason": "중복 입력"})
    check(
        "수납 무효화가 200, 배분도 함께 취소",
        status == 200 and all(a["reversed_at"] for a in voided.get("allocations", [])),
        f"status={status}, body={voided}",
    )
    c = charge("rent")
    check(
        "월세가 다시 배분 0 (SCHEDULED, 잔액 600,000)",
        (c.get("state"), c.get("balance")) == ("SCHEDULED", 600_000),
        f"charge={c}",
    )
    check(
        "취소된 배분도 이력으로 남는다 (월세에 붙었던 2건)",
        len(c.get("allocations", [])) == 2,
        f"n={len(c.get('allocations', []))}",
    )
    status, _ = call("POST", f"/receipts/{r2['id']}/void", token, {"reason": "또"})
    check("이미 무효화된 수납을 또 무효화하면 409", status == 409, f"status={status}")

    status, canceled = call("POST", f"/charges/{ids['maint']}/cancel", token, {"reason": "면제"})
    check(
        "배분이 정리된 관리비는 취소된다",
        status == 200 and canceled.get("state") == "CANCELED",
        f"status={status}",
    )
    status, rows = call("GET", f"/charges?lease_id={lease_id}", token)
    check("기본 목록에서 취소 청구는 빠진다", status == 200 and len(rows) == 1, f"n={len(rows)}")
    status, rows = call("GET", f"/charges?lease_id={lease_id}&include_canceled=true", token)
    check(
        "취소한 청구가 자동 생성으로 되살아나지 않는다",
        status == 200 and len(rows) == 2,
        f"n={len(rows)}",
    )
    return ids


# 검증번호가 맞는 가상의 사업자등록번호. 실재 여부는 확인하지 않았고 할 필요도 없다.
FAKE_BRN = "123-45-67891"


def commercial_and_jeonse_flow(token: str, my_id: str, today: date, label: str) -> None:
    """§3.1.5 상가 부가세, §3.1.6 전세·보증금 (§9.6 시나리오 12~19). 만든 것은 직접 지운다."""
    made: list[tuple[str, str]] = []  # 지울 순서의 역순으로 쌓는다
    receipts: list[str] = []
    start = (today - timedelta(days=400)).isoformat()
    end = (today + timedelta(days=60)).isoformat()

    def post(path: str, body: dict, kind: str | None = None) -> tuple[int, Any]:
        status, obj = call("POST", path, token, body)
        if kind and status == 201:
            made.append((kind, f"/{kind}s/{obj['id']}"))
        return status, obj

    try:
        print("\n[10] 상가 부가세 (§3.1.5, 시나리오 12·17)")
        _, shop = post(
            "/buildings",
            {"type": "COMMERCIAL", "name": f"스모크상가 {label}", "address": "서울 테스트로 2"},
            "building",
        )
        _, store = post(f"/buildings/{shop['id']}/units", {"label": "1층"}, "unit")
        made[-1] = ("unit", f"/units/{store['id']}")
        status, _ = post("/tenants", {"name": "가상상사", "business_reg_no": "123-45-67890"})
        check("검증번호가 틀린 사업자등록번호는 422", status == 422, f"status={status}")
        status, biz = post(
            "/tenants",
            {
                "name": f"가상상사 {label}",
                "business_name": "(주)가상상사",
                "business_reg_no": FAKE_BRN,
            },
            "tenant",
        )
        check(
            "사업자등록번호가 숫자 10자리로 저장",
            status == 201 and biz["business_reg_no"] == FAKE_BRN.replace("-", ""),
            f"status={status}, body={biz}",
        )
        lease_body = {
            "unit_id": store["id"],
            "tenant_id": biz["id"],
            "deposit": 30_000_000,
            "monthly_rent": 1_000_000,
            "maintenance_fee": 100_000,
            "start_date": start,
            "end_date": end,
            "payment_day": 10,
        }
        status, body = post("/leases", lease_body)
        check(
            "상가 계약에 부가세 설정이 없으면 422", status == 422, f"status={status}, body={body}"
        )
        status, shop_lease = post(
            "/leases",
            {**lease_body, "rent_vat_mode": "EXCLUSIVE", "maintenance_vat_mode": "EXCLUSIVE"},
            "lease",
        )
        if not check("부가세 '별도' 상가 계약이 201", status == 201, f"body={shop_lease}"):
            return
        status, rows = call("GET", f"/charges?lease_id={shop_lease['id']}", token)
        by_type = {c["type"]: c for c in rows} if status == 200 else {}
        rent, maint = by_type.get("RENT", {}), by_type.get("MAINTENANCE", {})
        check(
            "월세 청구 1,100,000 = 공급가 1,000,000 + 부가세 100,000",
            (rent.get("amount"), rent.get("supply_amount"), rent.get("vat_amount"))
            == (1_100_000, 1_000_000, 100_000),
            f"rent={rent}",
        )
        check(
            "관리비 청구 110,000 (부가세 10,000)",
            (maint.get("amount"), maint.get("vat_amount")) == (110_000, 10_000),
            f"maint={maint}",
        )
        status, r = call(
            "POST",
            "/receipts",
            token,
            {
                "received_at": datetime.now(BUSINESS_TZ).replace(microsecond=0).isoformat(),
                "amount": 1_000_000,
                "payer_name": "(주)가상상사",
                "allocations": [{"charge_id": rent["id"], "amount": 1_000_000}],
            },
        )
        if status == 201:
            receipts.append(r["id"])
        _, c = call("GET", f"/charges/{rent['id']}", token)
        check(
            "공급가만 들어오면 잔액 100,000 부분 납부",
            (c.get("state"), c.get("balance")) == ("PARTIAL", 100_000),
            f"charge={c}",
        )
        status, c = call("PATCH", f"/charges/{maint['id']}", token, {"amount": 55_000})
        check(
            "관리비를 55,000으로 고치면 부가세가 5,000으로 다시 나뉜다",
            status == 200 and (c["vat_amount"], c["supply_amount"]) == (5_000, 50_000),
            f"status={status}, body={c}",
        )
        lease_path = f"/leases/{shop_lease['id']}"
        status, _ = call("PATCH", lease_path, token, {"deposit": None})
        check("PATCH 로 보증금을 null 로 보내면 422", status == 422, f"status={status}")
        status, _ = call("PATCH", lease_path, token, {"monthly_rent": 10**13})
        check("1조 원을 넘는 월세는 422", status == 422, f"status={status}")

        status, no_maint = post(
            "/leases",
            {**lease_body, "maintenance_fee": 0, "rent_vat_mode": "EXCLUSIVE"},
            "lease",
        )
        check(
            "관리비 0원 상가 계약은 관리비 부가세를 안 골라도 201",
            status == 201 and no_maint["maintenance_vat_mode"] == "NONE",
            f"status={status}, body={no_maint}",
        )
        path = f"/leases/{no_maint['id']}"
        status, _ = call("PATCH", path, token, {"maintenance_fee": 50_000})
        check("나중에 관리비를 넣으면서 부가세를 안 고르면 422", status == 422, f"status={status}")
        status, body = call(
            "PATCH", path, token, {"maintenance_fee": 50_000, "maintenance_vat_mode": "INCLUSIVE"}
        )
        check(
            "부가세를 함께 고르면 200",
            status == 200 and body["maintenance_vat_mode"] == "INCLUSIVE",
            f"status={status}, body={body}",
        )

        _, house = post(
            "/buildings",
            {"type": "VILLA", "name": f"스모크전세빌라 {label}", "address": "서울 테스트로 3"},
            "building",
        )
        _, flat = post(f"/buildings/{house['id']}/units", {"label": "302"}, "unit")
        made[-1] = ("unit", f"/units/{flat['id']}")
        _, home = post("/tenants", {"name": f"한전세 {label}"}, "tenant")
        status, _ = post(
            "/leases",
            {**lease_body, "unit_id": flat["id"], "tenant_id": home["id"], "lease_type": "JEONSE"},
        )
        check("월세가 있는 전세 계약은 422", status == 422, f"status={status}")

        print("\n[11] 전세와 보증금 기록 (§3.1.6, 시나리오 14·16·19)")
        jeonse_body = {
            "unit_id": flat["id"],
            "tenant_id": home["id"],
            "lease_type": "JEONSE",
            "deposit": 150_000_000,
            "monthly_rent": 0,
            "maintenance_fee": 50_000,
            "start_date": start,
            "end_date": end,
            "payment_day": 25,
        }
        status, jeonse = post("/leases", jeonse_body, "lease")
        if not check(
            "전세 계약이 201 (주택은 부가세 기본값 NONE)",
            status == 201 and jeonse["rent_vat_mode"] == "NONE",
            f"body={jeonse}",
        ):
            return
        status, rows = call("GET", f"/charges?lease_id={jeonse['id']}", token)
        check(
            "전세는 관리비 청구만 생긴다",
            status == 200 and [(c["type"], c["amount"]) for c in rows] == [("MAINTENANCE", 50_000)],
            f"rows={rows}",
        )
        status, _ = call("PATCH", f"/leases/{jeonse['id']}", token, {"monthly_rent": 100})
        check("전세 계약에 월세를 넣으면 422", status == 422, f"status={status}")

        dep = f"/leases/{jeonse['id']}/deposit-entries"
        status, summary = post(
            dep, {"kind": "DOWN_PAYMENT", "amount": 15_000_000, "occurred_on": start}
        )
        check("계약금 기록이 201", status == 201, f"status={status}, body={summary}")
        status, summary = post(dep, {"kind": "BALANCE", "amount": 135_000_000, "due_date": start})
        check(
            "잔금 예정을 넣으면 보유 15,000,000 / 예정 135,000,000 / 불일치 표시",
            status == 201
            and (summary["held"], summary["planned_in"], summary["mismatch"])
            == (15_000_000, 135_000_000, True),
            f"summary={summary}",
        )
        balance_id = next(e["id"] for e in summary["entries"] if e["kind"] == "BALANCE")
        status, summary = call(
            "PATCH", f"/deposit-entries/{balance_id}", token, {"occurred_on": start}
        )
        check(
            "잔금에 실제 날짜를 채우면 보유 150,000,000, 불일치 없음",
            status == 200 and (summary["held"], summary["mismatch"]) == (150_000_000, False),
            f"status={status}, summary={summary}",
        )
        status, _ = post(dep, {"kind": "FINAL_REFUND", "amount": 200_000_000, "occurred_on": end})
        check("보유보다 많이 돌려주면 409", status == 409, f"status={status}")

        status, renewed = post(
            "/leases",
            {
                **jeonse_body,
                "deposit": 160_000_000,
                "start_date": (today + timedelta(days=61)).isoformat(),
                "end_date": (today + timedelta(days=61 + 730)).isoformat(),
                "previous_lease_id": jeonse["id"],
            },
            "lease",
        )
        check("갱신 계약이 201", status == 201, f"status={status}, body={renewed}")
        _, old = call("GET", f"/leases/{jeonse['id']}/deposit", token)
        _, new = call("GET", f"/leases/{renewed['id']}/deposit", token)
        check(
            "갱신하면 이전 계약 보유 0, 새 계약 150,000,000 넘겨받음",
            (old["held"], new["held"]) == (0, 150_000_000),
            f"old={old['held']}, new={new['held']}",
        )
        status, new = post(
            f"/leases/{renewed['id']}/deposit-entries",
            {"kind": "INCREASE", "amount": 10_000_000, "occurred_on": renewed["start_date"]},
        )
        check(
            "증액분 10,000,000을 넣으면 새 계약 보유 160,000,000 = 계약 금액",
            status == 201 and (new["held"], new["mismatch"]) == (160_000_000, False),
            f"new={new}",
        )

        status, expiring = call("GET", "/leases/expiring?within_days=90", token)
        mine = {e["lease_id"]: e for e in expiring} if status == 200 else {}
        check(
            "만기 목록에 60일 남은 전세 계약이 있고, 2년 뒤 갱신 계약은 없다",
            jeonse["id"] in mine and renewed["id"] not in mine,
            f"status={status}",
        )

        transfer_in = next(e for e in new["entries"] if e["kind"] == "TRANSFER_IN")
        # 짝의 양쪽을 동시에 취소한다. 잠금 순서가 같으므로 교착(500) 없이 하나만 성공해야 한다.
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda entry_id: call(
                        "POST", f"/deposit-entries/{entry_id}/cancel", token, {"reason": "동시"}
                    )[0],
                    [transfer_in["id"], transfer_in["counterpart_id"]],
                )
            )
        check(
            "짝의 양쪽을 동시에 취소하면 하나는 200, 하나는 409",
            sorted(results) == [200, 409],
            f"statuses={results}",
        )
        _, new = call("GET", f"/leases/{renewed['id']}/deposit", token)
        check(
            "넘겨받음이 취소되어 새 계약에는 증액분만 남아 보유 10,000,000",
            new["held"] == 10_000_000,
            f"held={new['held']}",
        )
        _, old = call("GET", f"/leases/{jeonse['id']}/deposit", token)
        check("짝인 넘김도 함께 취소되어 이전 계약 보유 150,000,000", old["held"] == 150_000_000)
        call("PATCH", f"/leases/{jeonse['id']}", token, {"status": "ENDED"})
        _, expiring = call("GET", "/leases/expiring?within_days=0", token)
        row = next((e for e in expiring if e["lease_id"] == jeonse["id"]), {})
        check(
            "끝난 계약에 보증금이 남으면 목록에 '돌려줄 보증금 남음'으로 남는다",
            row.get("deposit_outstanding") is True,
            f"row={row}",
        )
        status, _ = call("DELETE", f"/leases/{jeonse['id']}", token)
        check("보증금 기록이 남은 계약 삭제는 409", status == 409, f"status={status}")

        # 정리: 보증금 기록을 모두 취소해야 계약을 지울 수 있다.
        for lease_id in (renewed["id"], jeonse["id"]):
            _, summary = call("GET", f"/leases/{lease_id}/deposit", token)
            for entry in summary["entries"]:
                if entry["canceled_at"] is None:
                    call(
                        "POST", f"/deposit-entries/{entry['id']}/cancel", token, {"reason": "정리"}
                    )
    finally:
        if receipts:
            purge_receipts(my_id, receipts)
        for kind, path in reversed(made):
            status, body = call("DELETE", path, token)
            check(f"정리: {kind} 삭제가 204", status == 204, f"{path} status={status}, body={body}")


def isolation_billing(other_token: str, charges: dict[str, str], receipts: list[str]) -> None:
    status, _ = call("GET", f"/charges/{charges['rent']}", other_token)
    check("다른 소유자가 내 청구를 조회하면 404", status == 404, f"status={status}")
    status, _ = call("GET", f"/receipts/{receipts[0]}", other_token)
    check("다른 소유자가 내 수납을 조회하면 404", status == 404, f"status={status}")
    status, lst = call("GET", "/charges", other_token)
    check(
        "다른 소유자의 청구 목록에 내 청구가 없다",
        status == 200 and all(c["id"] != charges["rent"] for c in lst),
    )
    status, _ = call(
        "POST",
        "/receipts",
        other_token,
        {
            "received_at": datetime.now(BUSINESS_TZ).isoformat(),
            "amount": 10_000,
            "allocations": [{"charge_id": charges["rent"], "amount": 10_000}],
        },
    )
    check("다른 소유자가 내 청구에 배분하면 404", status == 404, f"status={status}")


def purge_receipts(owner_id: str, receipt_ids: list[str]) -> None:
    """테스트 수납을 DB에서 지운다. 배분은 FK CASCADE 로 함께 지워진다."""
    from sqlalchemy import delete

    from app.core.db import SessionFactory, engine
    from app.models import Receipt

    async def run() -> None:
        async with SessionFactory() as session:
            await session.execute(
                delete(Receipt).where(
                    Receipt.owner_id == uuid.UUID(owner_id),
                    Receipt.id.in_([uuid.UUID(r) for r in receipt_ids]),
                )
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


if __name__ == "__main__":
    raise SystemExit(main())
