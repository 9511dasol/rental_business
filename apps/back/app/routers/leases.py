"""계약 CRUD. 기획서 §5.4.

unit_id·tenant_id·previous_lease_id는 클라이언트가 보낸 값이므로 전부 소유자
확인을 거친다. 복합 외래키가 DB에서도 막아주지만(§8.2), 거기까지 가면 500이
떨어진다. 404로 명확히 끊는다.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, exists, select, update
from sqlalchemy.orm import aliased

from app.core.config import get_settings
from app.core.db import SessionDep
from app.core.deps import ensure_exists, get_owned_or_404, integrity_guard
from app.core.security import CurrentUserId
from app.models import (
    Building,
    Charge,
    DepositEntry,
    Lease,
    PaymentAllocation,
    Tenant,
    Unit,
)
from app.models.enums import BuildingType, LeaseStatus, LeaseType, VatMode
from app.schemas import ExpiringLease, LeaseCreate, LeaseRead, LeaseUpdate
from app.schemas.lease import JEONSE_TERMS_ERROR
from app.services.billing_rules import today_in
from app.services.deposits import deposit_totals, transfer_on_renewal

router = APIRouter(prefix="/leases", tags=["leases"])

NOT_FOUND = "계약을 찾을 수 없습니다."


@router.get("", response_model=list[LeaseRead])
async def list_leases(
    session: SessionDep,
    owner_id: CurrentUserId,
    building_id: Annotated[uuid.UUID | None, Query()] = None,
    unit_id: Annotated[uuid.UUID | None, Query()] = None,
    status_filter: Annotated[LeaseStatus | None, Query(alias="status")] = None,
    lease_type: Annotated[LeaseType | None, Query()] = None,
) -> list[Lease]:
    """계약 목록. 만료가 가까운 순으로 돌려준다(§5.4의 만료 예정 화면)."""
    stmt = select(Lease).where(Lease.owner_id == owner_id).order_by(Lease.end_date)

    if building_id is not None:
        await ensure_exists(
            session, Building, building_id, owner_id, detail="건물을 찾을 수 없습니다."
        )
        stmt = stmt.join(Unit, Unit.id == Lease.unit_id).where(Unit.building_id == building_id)
    if unit_id is not None:
        stmt = stmt.where(Lease.unit_id == unit_id)
    if status_filter is not None:
        stmt = stmt.where(Lease.status == status_filter)
    if lease_type is not None:
        stmt = stmt.where(Lease.lease_type == lease_type)

    result = await session.execute(stmt)
    return list(result.scalars())


@router.get("/expiring", response_model=list[ExpiringLease])
async def list_expiring(
    session: SessionDep,
    owner_id: CurrentUserId,
    within_days: Annotated[int, Query(ge=0, le=730, description="만기까지 남은 날")] = 90,
) -> list[ExpiringLease]:
    """계약 만기 목록(§3.1.6). 돌려줄 보증금을 미리 준비하게 하려는 목록이다.

    들어가는 계약:
      - 진행 중(ACTIVE)이고 만기가 within_days 안에 있거나 이미 지난 계약
      - 끝났거나(ENDED) 취소됐거나(CANCELLED) 만기가 지났는데 보유 보증금이 남은 계약
    만기가 가까운 순이다.
    """
    today = today_in(get_settings().app_timezone)
    rows = (
        await session.execute(
            select(Lease, Unit.label, Building.id, Building.name, Tenant.name)
            .join(Unit, Unit.id == Lease.unit_id)
            .join(Building, Building.id == Unit.building_id)
            .join(Tenant, Tenant.id == Lease.tenant_id)
            .where(Lease.owner_id == owner_id, Lease.status != LeaseStatus.DRAFT)
            .order_by(Lease.end_date)
        )
    ).all()
    totals = await deposit_totals(session, owner_id, [row[0].id for row in rows])

    result: list[ExpiringLease] = []
    for lease, unit_label, building_id, building_name, tenant_name in rows:
        held = totals[lease.id].held
        days_left = (lease.end_date - today).days
        finished = lease.status in (LeaseStatus.ENDED, LeaseStatus.CANCELLED) or days_left < 0
        outstanding = finished and held > 0
        upcoming = lease.status == LeaseStatus.ACTIVE and days_left <= within_days
        if not (upcoming or outstanding):
            continue
        result.append(
            ExpiringLease(
                lease_id=lease.id,
                lease_type=lease.lease_type,
                status=lease.status,
                end_date=lease.end_date,
                days_left=days_left,
                deposit=lease.deposit,
                held_deposit=held,
                deposit_mismatch=held != lease.deposit,
                deposit_outstanding=outstanding,
                unit_id=lease.unit_id,
                unit_label=unit_label,
                building_id=building_id,
                building_name=building_name,
                tenant_id=lease.tenant_id,
                tenant_name=tenant_name,
            )
        )
    return result


def _resolve_vat_mode(
    chosen: VatMode | None, *, amount: int, building_type: BuildingType, label: str
) -> VatMode:
    """부가세 설정을 정한다(§3.1.5).

    상가 건물은 기본값을 두지 않는다. 금액이 있는 항목은 임대인이 반드시 골라야 한다.
    기본값을 '별도'로 켜 두면 간이과세 임대인의 청구가 10% 부풀어 자동으로 생긴다.
    그 밖의 건물은 NONE 이 기본이고 임대인이 바꿀 수 있다.
    """
    if chosen is not None:
        return chosen
    if building_type is BuildingType.COMMERCIAL and amount > 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"상가 계약은 {label}의 부가세 설정(NONE / EXCLUSIVE / INCLUSIVE)을 골라야 합니다."
            ),
        )
    return VatMode.NONE


@router.post("", response_model=LeaseRead, status_code=status.HTTP_201_CREATED)
async def create_lease(
    payload: LeaseCreate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    """계약 등록. previous_lease_id 가 있으면 갱신이다.

    갱신이면 이전 계약의 보유 보증금을 새 계약으로 넘기는 기록을 짝으로 만든다(§3.1.6).
    실제로 오간 차액(증액분·감액 반환)은 보증금 기록으로 따로 넣는다.
    """
    building_type = await session.scalar(
        select(Building.type)
        .join(Unit, Unit.building_id == Building.id)
        .where(Unit.id == payload.unit_id, Unit.owner_id == owner_id)
    )
    if building_type is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="호실을 찾을 수 없습니다.")
    await ensure_exists(
        session, Tenant, payload.tenant_id, owner_id, detail="임차인을 찾을 수 없습니다."
    )
    previous: Lease | None = None
    if payload.previous_lease_id is not None:
        # 잠근다. 같은 계약으로 갱신을 두 번 동시에 만들면 보증금이 두 번 넘어간다.
        previous = (
            await session.scalars(
                select(Lease)
                .where(Lease.id == payload.previous_lease_id, Lease.owner_id == owner_id)
                .with_for_update()
            )
        ).one_or_none()
        if previous is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="이전 계약을 찾을 수 없습니다.")

    values = payload.model_dump()
    values["rent_vat_mode"] = _resolve_vat_mode(
        payload.rent_vat_mode,
        # 전세는 월세 청구가 없다.
        amount=0 if payload.lease_type is LeaseType.JEONSE else payload.monthly_rent,
        building_type=building_type,
        label="월세",
    )
    values["maintenance_vat_mode"] = _resolve_vat_mode(
        payload.maintenance_vat_mode,
        amount=payload.maintenance_fee,
        building_type=building_type,
        label="관리비",
    )

    lease = Lease(**values, owner_id=owner_id)
    session.add(lease)
    async with integrity_guard(session, "계약을 저장할 수 없습니다."):
        await session.flush()
        if previous is not None:
            await transfer_on_renewal(
                session, owner_id, previous=previous, new=lease, on=lease.start_date
            )
        await session.commit()
    await session.refresh(lease)
    return lease


@router.get("/{lease_id}", response_model=LeaseRead)
async def get_lease(
    lease_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    return await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)


@router.patch("/{lease_id}", response_model=LeaseRead)
async def update_lease(
    lease_id: uuid.UUID,
    payload: LeaseUpdate,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> Lease:
    """계약 수정.

    호실·임차인은 바꿀 수 없다. 다른 호실의 계약이 되는 것은 수정이 아니라
    새 계약이고, 이미 발행된 청구가 엉뚱한 호실에 붙게 된다.
    """
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)
    was_cancelled = lease.status == LeaseStatus.CANCELLED
    changes = payload.model_dump(exclude_unset=True)

    # 상가 계약은 금액이 0원이던 항목을 처음 채울 때도 부가세 설정을 함께 골라야 한다(§3.1.5).
    # 등록할 때 0원 항목은 고르지 않아도 NONE 으로 저장되므로, 그 NONE 은 임대인의 선택이 아니다.
    building_type = await session.scalar(
        select(Building.type)
        .join(Unit, Unit.building_id == Building.id)
        .where(Unit.id == lease.unit_id, Unit.owner_id == owner_id)
    )
    if building_type is BuildingType.COMMERCIAL:
        for amount_field, mode_field, label in (
            ("monthly_rent", "rent_vat_mode", "월세"),
            ("maintenance_fee", "maintenance_vat_mode", "관리비"),
        ):
            newly_set = getattr(lease, amount_field) == 0 and changes.get(amount_field, 0) > 0
            if newly_set and mode_field not in changes:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"상가 계약의 {label}를 처음 넣을 때는 부가세 설정({mode_field})을 "
                        "함께 골라야 합니다."
                    ),
                )

    for field, value in changes.items():
        setattr(lease, field, value)

    # 날짜는 둘 중 하나만 보내도 순서가 깨질 수 있다. 병합된 결과로 다시 본다.
    # (LeaseUpdate의 validator는 보내지 않은 쪽을 모르므로 여기서 봐야 한다)
    if lease.end_date < lease.start_date:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="종료일이 시작일보다 빠를 수 없습니다.",
        )
    # 전세에 월세를 넣거나 보증금을 0원으로 만들면 안 된다. 전환은 갱신으로 한다(§3.1.6).
    if lease.lease_type is LeaseType.JEONSE and (lease.monthly_rent != 0 or lease.deposit <= 0):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=JEONSE_TERMS_ERROR)

    if lease.status == LeaseStatus.CANCELLED and not was_cancelled:
        await _cancel_unpaid_charges(session, owner_id, lease.id)

    async with integrity_guard(session, "계약을 수정할 수 없습니다."):
        await session.commit()
    await session.refresh(lease)
    return lease


def _untouched(owner_id: uuid.UUID):
    """배분 이력(취소된 것 포함)이 한 번도 없는 청구."""
    return ~exists().where(
        PaymentAllocation.owner_id == owner_id,
        PaymentAllocation.charge_id == Charge.id,
    )


async def _cancel_unpaid_charges(session, owner_id: uuid.UUID, lease_id: uuid.UUID) -> None:
    """계약이 취소되면 자동 생성된 청구가 미수로 남지 않게 함께 취소한다.

    유효한 배분이 남은 청구는 건드리지 않는다. 받은 돈이 걸려 있으므로 사용자가
    배분을 먼저 정리해야 한다.
    """
    active_allocation = exists().where(
        PaymentAllocation.owner_id == owner_id,
        PaymentAllocation.charge_id == Charge.id,
        PaymentAllocation.reversed_at.is_(None),
    )
    await session.execute(
        update(Charge)
        .where(
            Charge.owner_id == owner_id,
            Charge.lease_id == lease_id,
            Charge.canceled_at.is_(None),
            ~active_allocation,
        )
        .values(canceled_at=datetime.now(UTC), canceled_reason="계약 취소에 따른 자동 취소")
        .execution_options(synchronize_session=False)
    )


@router.delete("/{lease_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_lease(
    lease_id: uuid.UUID,
    session: SessionDep,
    owner_id: CurrentUserId,
) -> None:
    """계약 삭제. 수납이 한 번이라도 배분된 청구가 있거나, 취소하지 않은 보증금 기록이
    있으면 거부된다. 보증금 기록을 모두 취소하면 지울 수 있다(§3.1.6).

    청구는 조회할 때 자동으로 생기므로(§3.1.1), 잘못 등록한 계약도 이미 청구를 갖고
    있을 수 있다. 배분 이력이 전혀 없는 청구는 계약에서 파생된 값일 뿐이라 함께 지운다.
    배분 이력이 있는 청구는 charges -> leases RESTRICT 가 삭제를 막는다.

    중도 종료는 삭제가 아니라 status를 ENDED로 바꾸는 것이다(§5.4).
    """
    lease = await get_owned_or_404(session, Lease, lease_id, owner_id, detail=NOT_FOUND)

    # 보증금 기록을 건드리므로 routers/deposits.py 의 _lock_entries 와 같은 순서로 잠근다:
    # 이 계약과, 갱신 넘김으로 짝이 걸린 상대 계약을 id 순서로 먼저, 기록은 그 뒤에.
    # 순서가 다르면 짝 취소와 교착이 생긴다. 잠근 뒤에 보는 '취소 안 된 기록' 검사는
    # 동시에 들어오는 새 기록과도 줄을 선다.
    partner = aliased(DepositEntry)
    partner_leases = select(partner.lease_id).where(
        partner.owner_id == owner_id,
        partner.id.in_(
            select(DepositEntry.counterpart_id).where(
                DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease.id
            )
        ),
    )
    await session.execute(
        select(Lease.id)
        .where(
            Lease.owner_id == owner_id,
            (Lease.id == lease.id) | Lease.id.in_(partner_leases),
        )
        .order_by(Lease.id)
        .with_for_update()
    )

    live_deposit = await session.scalar(
        select(
            exists().where(
                DepositEntry.owner_id == owner_id,
                DepositEntry.lease_id == lease.id,
                DepositEntry.canceled_at.is_(None),
            )
        )
    )
    if live_deposit:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="보증금 기록이 있는 계약은 삭제할 수 없습니다. 기록을 먼저 취소하세요.",
        )
    # 취소한 기록만 남았다. 다른 계약의 짝(갱신 넘김)이 이 계약의 기록을 가리키면 먼저 끊는다.
    mine = select(DepositEntry.id).where(
        DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease.id
    )
    await session.execute(
        update(DepositEntry)
        .where(DepositEntry.owner_id == owner_id, DepositEntry.counterpart_id.in_(mine))
        .values(counterpart_id=None)
        .execution_options(synchronize_session=False)
    )
    await session.execute(
        delete(DepositEntry).where(
            DepositEntry.owner_id == owner_id, DepositEntry.lease_id == lease.id
        )
    )

    await session.execute(
        delete(Charge).where(
            Charge.owner_id == owner_id,
            Charge.lease_id == lease.id,
            _untouched(owner_id),
        )
    )
    await session.delete(lease)
    async with integrity_guard(
        session,
        "수납 이력이 있는 계약은 삭제할 수 없습니다. 상태를 ENDED 또는 CANCELLED로 바꾸세요.",
    ):
        await session.commit()
