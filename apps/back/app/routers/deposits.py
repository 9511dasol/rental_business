"""보증금 기록 API. 기획서 §3.1.6 (결정 D-045).

규칙과 잠금은 services/deposits.py 에 있다. 여기서는 요청을 받아 서비스를 부르고,
바뀐 뒤의 계약 보증금 현황을 돌려준다.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from app.core.db import SessionDep
from app.core.deps import get_owned_or_404
from app.core.security import CurrentUserId
from app.models import Lease
from app.schemas import DepositEntryCreate, DepositEntryUpdate, DepositSummary
from app.schemas.billing import ReasonIn
from app.services import deposits as deposit_service
from app.services.locks import LEASE_NOT_FOUND

lease_deposits = APIRouter(prefix="/leases/{lease_id}", tags=["deposits"])
deposit_entries = APIRouter(prefix="/deposit-entries", tags=["deposits"])


@lease_deposits.get("/deposit", response_model=DepositSummary)
async def get_deposit(
    lease_id: uuid.UUID, session: SessionDep, owner_id: CurrentUserId
) -> DepositSummary:
    """계약의 보증금 현황과 기록 전체(취소한 것 포함)."""
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=LEASE_NOT_FOUND)
    return await deposit_service.deposit_summary(session, owner_id, lease)


@lease_deposits.post(
    "/deposit-entries", response_model=DepositSummary, status_code=status.HTTP_201_CREATED
)
async def create_deposit_entry(
    lease_id: uuid.UUID,
    payload: DepositEntryCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> DepositSummary:
    """보증금을 받거나 돌려준 기록, 또는 예정을 넣는다."""
    lease = await deposit_service.add_entry(session, owner_id, lease_id, payload)
    return await deposit_service.deposit_summary(session, owner_id, lease)


@deposit_entries.patch("/{entry_id}", response_model=DepositSummary)
async def update_deposit_entry(
    entry_id: uuid.UUID,
    payload: DepositEntryUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> DepositSummary:
    """예정 기록에 실제 날짜를 채우거나 날짜·메모를 고친다."""
    changes = payload.model_dump(exclude_unset=True)
    lease = await deposit_service.update_entry(session, owner_id, entry_id, changes)
    return await deposit_service.deposit_summary(session, owner_id, lease)


@deposit_entries.post("/{entry_id}/cancel", response_model=DepositSummary)
async def cancel_deposit_entry(
    entry_id: uuid.UUID,
    payload: ReasonIn,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> DepositSummary:
    """기록 취소. 갱신 넘김 기록이면 짝도 함께 취소한다."""
    lease = await deposit_service.cancel_entry(session, owner_id, entry_id, payload.reason)
    return await deposit_service.deposit_summary(session, owner_id, lease)
