"""라우터 공통 의존성과 조회 헬퍼.

소유자 격리는 세 겹이다.
  1. DB: 복합 외래키로 다른 소유자의 행을 엮는 것이 구조적으로 불가능 (기획서 §8.2)
  2. 조회: 모든 SELECT에 owner_id 조건 (이 모듈)
  3. 토큰: owner_id는 요청 본문이 아니라 검증된 JWT의 sub에서만 온다 (core/security.py)

클라이언트가 보낸 ID는 어디서도 소유자 판단에 쓰지 않는다(§8.3).
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import Base


@asynccontextmanager
async def integrity_guard(session: AsyncSession, message: str) -> AsyncIterator[None]:
    """DB 제약 위반을 500이 아니라 409로 돌려준다.

    §8.3의 제약들(호실 번호 중복, 청구 멱등성, 참조 무결성)은 정상적인 업무
    상황에서도 걸린다. 드라이버 예외를 그대로 흘리면 사용자는 무엇이 잘못됐는지
    알 수 없고, 원본 메시지에는 내부 제약 이름이 노출된다.
    """
    try:
        yield
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail=message) from exc


async def get_owned_or_404[ModelT: Base](
    session: AsyncSession,
    model: type[ModelT],
    entity_id: uuid.UUID,
    owner_id: uuid.UUID,
    *,
    detail: str = "찾을 수 없습니다.",
) -> ModelT:
    """소유자가 일치하는 행 하나를 가져온다. 없거나 남의 것이면 404.

    '존재하지 않음'과 '권한 없음'을 구분해 응답하지 않는다. 403을 돌려주면
    그 ID가 실재한다는 사실이 새어나간다.
    """
    table: Any = model
    result = await session.execute(
        select(model).where(table.id == entity_id, table.owner_id == owner_id)
    )
    obj = result.scalar_one_or_none()
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=detail)
    return obj


async def ensure_exists[ModelT: Base](
    session: AsyncSession,
    model: type[ModelT],
    entity_id: uuid.UUID,
    owner_id: uuid.UUID,
    *,
    detail: str,
) -> None:
    """참조 대상이 내 것인지만 확인한다. 객체 자체가 필요 없을 때 쓴다."""
    await get_owned_or_404(session, model, entity_id, owner_id, detail=detail)
