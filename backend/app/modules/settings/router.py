# ruff: noqa: B008
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.settings.schemas import SettingsPatch
from app.modules.settings.service import get_settings, update_settings

router = APIRouter(tags=["settings"])


def output(settings):
    return {
        column.key: getattr(settings, column.key)
        for column in settings.__table__.columns
    }


@router.get("/settings/checkout")
async def public_checkout_settings(session: AsyncSession = Depends(get_db)):
    settings = await get_settings(session)
    return {
        "preorder_deposit_percentage": settings.preorder_deposit_percentage,
        "standard_refund_percentage": settings.standard_refund_percentage,
    }


@router.get("/admin/settings")
async def admin_settings(
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("settings.read")),
):
    return output(await get_settings(session))


@router.patch("/admin/settings")
async def patch_settings(
    payload: SettingsPatch,
    request: Request,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("settings.update")),
):
    changes = payload.model_dump(exclude_unset=True)
    if payload.messaging is not None:
        changes["messaging"] = payload.messaging.model_dump()
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422)
    return output(
        await update_settings(
            session, changes, actor_id=user.id, request_id=request.state.request_id
        )
    )
