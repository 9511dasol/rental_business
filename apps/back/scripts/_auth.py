"""개발 스크립트가 공유하는 Supabase 로그인.

자격증명은 .env에만 두고 명령줄이나 출력에 올리지 않는다.
앱 코드는 이 모듈을 import 하지 않는다. 개발 편의 전용이다.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

API_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(API_ROOT / ".env")


class AuthError(RuntimeError):
    pass


def fetch_token(email_key: str = "DEV_TEST_EMAIL", password_key: str = "DEV_TEST_PASSWORD") -> str:
    """이메일/비밀번호로 로그인해 액세스 토큰을 돌려준다."""
    required = ["SUPABASE_PROJECT_REF", "SUPABASE_ANON_KEY", email_key, password_key]
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise AuthError(f".env에 다음 항목이 없습니다: {', '.join(missing)}")

    ref = os.environ["SUPABASE_PROJECT_REF"]
    anon_key = os.environ["SUPABASE_ANON_KEY"]

    request = urllib.request.Request(
        f"https://{ref}.supabase.co/auth/v1/token?grant_type=password",
        method="POST",
        headers={
            "apikey": anon_key,
            "Authorization": f"Bearer {anon_key}",
            "Content-Type": "application/json",
        },
        data=json.dumps(
            {"email": os.environ[email_key], "password": os.environ[password_key]}
        ).encode(),
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        # 응답 본문에 비밀번호는 들어 있지 않다. 원인 파악에 필요하므로 그대로 올린다.
        raise AuthError(f"로그인 실패 ({exc.code}): {exc.read().decode(errors='replace')}") from exc
    except urllib.error.URLError as exc:
        raise AuthError(f"Supabase에 접속할 수 없습니다: {exc.reason}") from exc

    token = payload.get("access_token")
    if not token:
        raise AuthError(f"access_token이 응답에 없습니다: {sorted(payload)}")
    return token


def has_second_account() -> bool:
    return bool(os.environ.get("DEV_TEST_EMAIL_2") and os.environ.get("DEV_TEST_PASSWORD_2"))
