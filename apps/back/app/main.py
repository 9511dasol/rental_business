"""FastAPI 진입점."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.db import engine
from app.routers import buildings, charges, deposits, leases, me, receipts, tenants, units

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    # 커넥션 풀을 정리하지 않으면 재시작 시 Supabase 쪽 커넥션이 남는다.
    await engine.dispose()


app = FastAPI(
    title="빌라매니저 API",
    description="임대사업자용 부동산 관리 API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """인증 없이 호출할 수 있는 유일한 엔드포인트다."""
    return {"status": "ok", "env": settings.app_env}


app.include_router(me.router)
app.include_router(buildings.router)
app.include_router(units.building_units)
app.include_router(units.units)
app.include_router(tenants.router)
app.include_router(leases.router)
app.include_router(deposits.lease_deposits)
app.include_router(deposits.deposit_entries)
app.include_router(charges.router)
app.include_router(receipts.router)
app.include_router(receipts.allocations_router)
