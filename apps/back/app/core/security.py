"""Supabase Auth 액세스 토큰 검증.

Supabase 는 비대칭 서명키(ES256/RS256)와 JWKS 엔드포인트로 옮겨갔고, 레거시
공유 HS256 시크릿은 2026년 말 폐기 예정이다. 공개키로만 검증하므로 백엔드가
서명 비밀을 들고 있을 필요가 없다.

python-jose 는 쓰지 않는다. CVE-2026-85394(Critical)가 미패치 상태이고
Python 3.14 지원도 없다.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.core.config import get_settings

_settings = get_settings()

# Supabase 는 JWKS 를 10분간 캐시하며 그보다 오래 캐시하지 말라고 안내한다.
# 키 교체(rotation)가 늦게 반영되면 폐기된 키를 계속 신뢰하게 된다.
_jwk_client = PyJWKClient(_settings.jwks_url, cache_keys=True, lifespan=600)

_bearer = HTTPBearer(auto_error=True)

ALGORITHMS = ["ES256", "RS256"]


def _decode(token: str) -> dict[str, Any]:
    signing_key = _jwk_client.get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=ALGORITHMS,
        audience="authenticated",
        issuer=_settings.jwt_issuer,
        options={"require": ["exp", "sub", "aud", "iss"]},
    )


async def get_current_claims(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
) -> dict[str, Any]:
    """토큰을 검증하고 클레임을 돌려준다."""
    try:
        # PyJWKClient 는 동기 HTTP 를 쓴다. 캐시 미스일 때 이벤트 루프를 막지 않도록 분리한다.
        claims = await run_in_threadpool(_decode, credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="유효하지 않은 토큰입니다.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    # service_role 토큰을 사용자 토큰처럼 재생(replay)하지 못하게 막는다.
    if claims.get("role") != "authenticated":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="사용자 토큰이 아닙니다.",
        )

    return claims


CurrentClaims = Annotated[dict[str, Any], Depends(get_current_claims)]


async def get_current_user_id(claims: CurrentClaims) -> uuid.UUID:
    """사용자 UUID(=profiles.id, 모든 owner_id 의 출처).

    클레임 검증은 get_current_claims 가 이미 끝냈다. 여기서는 꺼내기만 한다.
    """
    try:
        return uuid.UUID(claims["sub"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="토큰에 올바른 사용자 식별자가 없습니다.",
        ) from exc


CurrentUserId = Annotated[uuid.UUID, Depends(get_current_user_id)]
