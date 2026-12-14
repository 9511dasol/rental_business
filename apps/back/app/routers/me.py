"""현재 로그인한 사용자.

프론트엔드가 토큰이 유효한지, profiles 행이 제대로 만들어졌는지 확인하는 용도다.
가입 시 auth.users 트리거가 profiles를 만드는데(마이그레이션 0001), 그 트리거가
실패하면 여기서 404가 난다.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict

from app.core.db import SessionDep
from app.core.security import CurrentClaims, CurrentUserId
from app.models import Profile

router = APIRouter(tags=["me"])


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str | None
    phone: str | None
    # profiles 테이블에는 이메일이 없다. auth.users 가 소유하는 값이므로
    # 복제하지 않고 토큰 클레임에서 가져온다.
    email: str | None = None


@router.get("/me", response_model=ProfileRead)
async def read_me(
    session: SessionDep, owner_id: CurrentUserId, claims: CurrentClaims
) -> ProfileRead:
    profile = await session.get(Profile, owner_id)
    if profile is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=(
                "프로필이 없습니다. auth.users 가입 트리거(on_auth_user_created)가 "
                "동작했는지 확인하세요."
            ),
        )
    return ProfileRead.model_validate(profile).model_copy(
        update={"email": claims.get("email")}
    )
