# ruff: noqa: B008

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from app.db.session import get_db
from app.modules.audit.service import record_audit
from app.modules.identity.dependencies import (
    current_user,
    require_origin,
    require_permission,
)
from app.modules.identity.models import Permission, RefreshToken, Role, User
from app.modules.identity.schemas import (
    LoginRequest,
    PasswordChangeRequest,
    ResetPasswordRequest,
    RoleChangeRequest,
    StatusChangeRequest,
    TokenResponse,
    UserCreateRequest,
    UserListResponse,
    UserResponse,
    UserUpdateRequest,
)
from app.modules.identity.security import (
    DUMMY_PASSWORD_HASH,
    LoginRateLimiter,
    create_access_token,
    hash_password,
    hash_refresh_token,
    make_refresh_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
users_router = APIRouter(tags=["users"])
rate_limiter = LoginRateLimiter()


def _user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        full_name=user.full_name,
        username=user.username,
        email=user.email,
        is_active=user.is_active,
        role=user.role.name,
        permissions=sorted(permission.code for permission in user.role.permissions),
    )


def _set_refresh_cookie(
    response: Response,
    raw_token: str,
    settings: Settings,
    expires_at: datetime | None = None,
) -> None:
    secure = settings.refresh_cookie_secure
    if secure is None:
        secure = settings.app_env == "production"
    secure = secure or settings.app_env == "production"
    response.set_cookie(
        settings.refresh_cookie_name,
        raw_token,
        max_age=max(0, int((expires_at - datetime.now(UTC)).total_seconds()))
        if expires_at
        else settings.refresh_session_lifetime_seconds,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/v1/auth",
    )


async def _issue_session(
    session: AsyncSession, user: User, settings: Settings
) -> tuple[str, str]:
    raw = make_refresh_token()
    session_id = uuid4()
    token = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw),
        session_id=session_id,
        expires_at=datetime.now(UTC)
        + timedelta(seconds=settings.refresh_session_lifetime_seconds),
    )
    session.add(token)
    access = create_access_token(user.id, session_id, user.token_version, settings)
    return raw, access


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_db),
) -> TokenResponse:
    require_origin(request)
    identifier = payload.identifier.strip().lower()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"identifier:{identifier}", f"ip:{client_ip}")
    result = await session.execute(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(
            or_(
                func.lower(User.username) == identifier,
                func.lower(User.email) == identifier,
            )
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    matches = result.scalars().all()
    user = matches[0] if len(matches) == 1 else None
    verified = verify_password(
        payload.password, user.password_hash if user else DUMMY_PASSWORD_HASH
    )
    if user is None or not user.is_active or not verified:
        rate_limiter.failed(f"identifier:{identifier}", f"ip:{client_ip}")
        raise HTTPException(status_code=401)
    user.last_login_at = datetime.now(UTC)
    raw, access = await _issue_session(session, user, request.app.state.settings)
    await record_audit(
        session,
        actor_type="user",
        actor_id=user.id,
        action="auth.login",
        entity_type="users",
        entity_id=str(user.id),
        request_id=request.state.request_id,
    )
    await session.commit()
    rate_limiter.succeeded(f"identifier:{identifier}", f"ip:{client_ip}")
    _set_refresh_cookie(response, raw, request.app.state.settings)
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=access,
        expires_in=request.app.state.settings.access_token_lifetime_seconds,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request, response: Response, session: AsyncSession = Depends(get_db)
):
    require_origin(request)
    raw = request.cookies.get(request.app.state.settings.refresh_cookie_name)
    if not raw:
        raise HTTPException(status_code=401)
    token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw))
    )
    if token is None:
        raise HTTPException(status_code=401)
    user = await session.scalar(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == token.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    token = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.id == token.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if token.revoked_at is not None:
        await session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.session_id == token.session_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now, revocation_reason="rotated_token_reuse")
        )
        await record_audit(
            session,
            actor_type="user",
            actor_id=token.user_id,
            action="auth.refresh_reuse",
            entity_type="users",
            entity_id=str(token.user_id),
        )
        await session.commit()
        raise HTTPException(status_code=401)
    if user is None or not user.is_active or token.expires_at <= now:
        raise HTTPException(status_code=401)
    token.revoked_at = now
    token.revocation_reason = "rotated"
    await session.flush()
    replacement_raw = make_refresh_token()
    replacement = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(replacement_raw),
        session_id=token.session_id,
        expires_at=token.expires_at,
    )
    session.add(replacement)
    await session.flush()
    token.replaced_by_id = replacement.id
    await record_audit(
        session,
        actor_type="user",
        actor_id=user.id,
        action="auth.refresh",
        entity_type="users",
        entity_id=str(user.id),
    )
    access = create_access_token(
        user.id, token.session_id, user.token_version, request.app.state.settings
    )
    await session.commit()
    _set_refresh_cookie(
        response, replacement_raw, request.app.state.settings, replacement.expires_at
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=access,
        expires_in=request.app.state.settings.access_token_lifetime_seconds,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request, response: Response, session: AsyncSession = Depends(get_db)
) -> None:
    require_origin(request)
    raw = request.cookies.get(request.app.state.settings.refresh_cookie_name)
    if raw:
        token = await session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_refresh_token(raw)
            )
        )
        if token:
            await session.scalar(
                select(User).where(User.id == token.user_id).with_for_update()
            )
            await session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.session_id == token.session_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(UTC), revocation_reason="logout")
            )
            await record_audit(
                session,
                actor_type="user",
                actor_id=token.user_id,
                action="auth.logout",
                entity_type="users",
                entity_id=str(token.user_id),
            )
            await session.commit()
    response.delete_cookie(
        request.app.state.settings.refresh_cookie_name, path="/api/v1/auth"
    )


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    request: Request,
    response: Response,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    require_origin(request)
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC), revocation_reason="logout_all")
    )
    user.token_version += 1
    await record_audit(
        session,
        actor_type="user",
        actor_id=user.id,
        action="auth.logout_all",
        entity_type="users",
        entity_id=str(user.id),
    )
    await session.commit()
    response.delete_cookie(
        request.app.state.settings.refresh_cookie_name, path="/api/v1/auth"
    )


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(current_user)) -> UserResponse:
    return _user_response(user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    request: Request,
    payload: PasswordChangeRequest,
    response: Response,
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_db),
) -> None:
    require_origin(request)
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=401)
    await record_audit(
        session,
        actor_type="user",
        actor_id=user.id,
        action="auth.change_password",
        entity_type="users",
        entity_id=str(user.id),
    )
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = datetime.now(UTC)
    user.token_version += 1
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC), revocation_reason="password_change")
    )
    await session.commit()
    response.delete_cookie(
        request.app.state.settings.refresh_cookie_name, path="/api/v1/auth"
    )


@users_router.post("/users", response_model=UserResponse, status_code=201)
async def create_user(
    payload: UserCreateRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("users.create")),
):
    role = await session.get(Role, payload.role_id)
    if role is None:
        raise ResourceNotFoundError()
    if role.name != "worker":
        raise PermissionDeniedError()
    new_user = User(
        full_name=payload.full_name,
        username=payload.username.strip(),
        email=payload.email.strip().lower(),
        password_hash=hash_password(payload.password),
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(new_user)
    try:
        await session.flush()
        await record_audit(
            session,
            actor_type="user",
            actor_id=user.id,
            action="users.create",
            entity_type="users",
            entity_id=str(new_user.id),
            request_id=request.state.request_id,
        )
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError() from error
    await session.refresh(new_user)
    loaded = await session.scalar(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == new_user.id)
    )
    return _user_response(loaded)


@users_router.get("/users", response_model=UserListResponse)
async def list_users(
    limit: int = 20,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("users.read")),
):
    limit = min(max(limit, 1), 100)
    total = await session.scalar(select(func.count()).select_from(User))
    rows = (
        (
            await session.execute(
                select(User)
                .options(selectinload(User.role).selectinload(Role.permissions))
                .order_by(User.created_at)
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return UserListResponse(
        items=[_user_response(row) for row in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@users_router.get("/users/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("users.read")),
):
    row = await session.scalar(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == user_id)
    )
    if row is None:
        raise ResourceNotFoundError()
    return _user_response(row)


@users_router.get("/roles")
async def list_roles(
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("roles.read")),
):
    rows = (
        (
            await session.execute(
                select(Role).options(selectinload(Role.permissions)).order_by(Role.name)
            )
        )
        .scalars()
        .all()
    )
    return [
        {
            "id": role.id,
            "name": role.name,
            "description": role.description,
            "is_system_role": role.is_system_role,
            "permissions": sorted(permission.code for permission in role.permissions),
        }
        for role in rows
    ]


@users_router.get("/roles/{role_id}")
async def get_role(
    role_id: UUID,
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("roles.read")),
):
    role = await session.scalar(
        select(Role).options(selectinload(Role.permissions)).where(Role.id == role_id)
    )
    if role is None:
        raise ResourceNotFoundError()
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description,
        "is_system_role": role.is_system_role,
        "permissions": sorted(permission.code for permission in role.permissions),
    }


@users_router.get("/permissions")
async def list_permissions(
    session: AsyncSession = Depends(get_db),
    _: User = Depends(require_permission("permissions.read")),
):
    rows = (
        (await session.execute(select(Permission).order_by(Permission.code)))
        .scalars()
        .all()
    )
    return [
        {
            "id": permission.id,
            "code": permission.code,
            "description": permission.description,
        }
        for permission in rows
    ]


@users_router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permission("users.update")),
):
    row = await session.scalar(
        select(User)
        .options(selectinload(User.role))
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise ResourceNotFoundError()
    if row.role.name == "owner":
        raise PermissionDeniedError()
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value.strip().lower() if field == "email" else value)
    try:
        await session.flush()
        await record_audit(
            session,
            actor_type="user",
            actor_id=actor.id,
            action="users.update",
            entity_type="users",
            entity_id=str(row.id),
            request_id=request.state.request_id,
        )
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise ConflictError() from error
    loaded = await session.scalar(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == row.id)
    )
    return _user_response(loaded)


@users_router.patch("/users/{user_id}/role", response_model=UserResponse)
async def change_role(
    user_id: UUID,
    payload: RoleChangeRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permission("users.change_role")),
):
    row = await session.scalar(
        select(User)
        .options(selectinload(User.role))
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    role = await session.get(Role, payload.role_id)
    if row is None or role is None:
        raise ResourceNotFoundError()
    if row.role.name == "owner":
        raise PermissionDeniedError()
    if role.name != "worker":
        raise PermissionDeniedError()
    row.role = role
    await session.flush()
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor.id,
        action="users.change_role",
        entity_type="users",
        entity_id=str(row.id),
        new_values={"role_id": str(role.id)},
        request_id=request.state.request_id,
    )
    await session.commit()
    loaded = await session.scalar(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == row.id)
    )
    return _user_response(loaded)


@users_router.patch("/users/{user_id}/status", response_model=UserResponse)
async def change_status(
    user_id: UUID,
    payload: StatusChangeRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permission("users.change_status")),
):
    row = await session.scalar(
        select(User)
        .options(selectinload(User.role))
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise ResourceNotFoundError()
    if row.role.name == "owner":
        raise PermissionDeniedError()
    row.is_active = payload.is_active
    if not payload.is_active:
        row.token_version += 1
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == row.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC), revocation_reason="deactivation")
        )
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor.id,
        action="users.change_status",
        entity_type="users",
        entity_id=str(row.id),
        new_values={"is_active": payload.is_active},
        request_id=request.state.request_id,
    )
    await session.commit()
    loaded = await session.scalar(
        select(User)
        .options(selectinload(User.role).selectinload(Role.permissions))
        .where(User.id == row.id)
    )
    return _user_response(loaded)


@users_router.post("/users/{user_id}/reset-password", status_code=204)
async def reset_password(
    user_id: UUID,
    payload: ResetPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
    actor: User = Depends(require_permission("users.reset_password")),
):
    row = await session.scalar(
        select(User)
        .options(selectinload(User.role))
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None or row.role.name == "owner":
        raise PermissionDeniedError()
    row.password_hash = hash_password(payload.new_password)
    row.password_changed_at = datetime.now(UTC)
    row.token_version += 1
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == row.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC), revocation_reason="admin_reset")
    )
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor.id,
        action="users.reset_password",
        entity_type="users",
        entity_id=str(row.id),
        request_id=request.state.request_id,
    )
    await session.commit()
