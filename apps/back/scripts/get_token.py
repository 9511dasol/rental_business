"""개발용: Supabase 액세스 토큰을 표준출력에 찍는다.

API를 손으로 찔러볼 때 쓴다. 토큰만 출력하므로 셸 변수로 바로 받을 수 있다.

    # PowerShell
    $t = uv run python scripts/get_token.py
    curl -H "Authorization: Bearer $t" http://127.0.0.1:8000/me

필요한 .env 항목은 .env.example 참조. **테스트 계정 전용이다.**
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _auth import AuthError, fetch_token  # noqa: E402


def main() -> int:
    try:
        print(fetch_token())
    except AuthError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
