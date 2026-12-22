# ruff: noqa: B008

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.modules.identity.models import RefreshToken, Role, User
from app.modules.identity.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


async def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    settings: Settings = request.app.state.settings
    claims = decode_access_token(credentials.credentials, settings)
    try:
        user_id = UUID(claims["sub"])
        session_id = UUID(claims["sid"])
        token_version = int(claims["token_version"])
    except (KeyError, TypeError, ValueError) as error:
        raise HTTPException(status_code=401) from error

    result = await session.execute(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == user_id, User.is_active.is_(True))
        # Readers can run together. Account changes still wait for in-flight reads.
        .with_for_update(read=request.method in {"GET", "HEAD"})
        .execution_options(populate_existing=True)
    )
    user = result.scalar_one_or_none()
    if user is None or user.token_version != token_version:
        raise HTTPException(status_code=401)
    live_session = await session.scalar(
        select(RefreshToken.id).where(
            RefreshToken.user_id == user.id,
            RefreshToken.session_id == session_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > datetime.now(UTC),
        )
    )
    if live_session is None:
        raise HTTPException(status_code=401)
    request.state.user = user
    return user


def require_permission(permission_code: str) -> Callable:
    async def dependency(user: User = Depends(current_user)) -> User:
        if (
            user.role is None
            or user.role.name != "owner"
            or not any(
                permission.code == permission_code
                for permission in user.role.permissions
            )
        ):
            raise HTTPException(status_code=403)
        return user

    return dependency


def require_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    trusted = request.app.state.settings.trusted_origins
    if not origin or origin not in trusted:
        raise HTTPException(status_code=403)
