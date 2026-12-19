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
