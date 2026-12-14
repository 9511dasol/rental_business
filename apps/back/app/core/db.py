"""DB 엔진과 세션.

요청 1건 = 트랜잭션 1건으로 둔다. 정상 종료 시 커밋, 예외 시 롤백한다.
배분 확정처럼 여러 테이블을 한꺼번에 바꾸는 작업이 중간 상태로 남지 않게 하기 위한
기본 장치다(기획서 §8.3).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

engine = create_async_engine(
    _settings.database_url,
    # 풀러를 거치면 끊어진 커넥션을 받을 수 있다. 쓰기 전에 살아있는지 확인한다.
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=5,
    echo=_settings.app_env == "local",
)

# expire_on_commit=False: 커밋 후에도 응답 직렬화에서 객체 속성을 읽어야 한다.
# (지연 로딩이 일어나면 async 컨텍스트 밖에서 터진다)
SessionFactory = async_sessionmaker(engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()


SessionDep = Annotated[AsyncSession, Depends(get_session)]
