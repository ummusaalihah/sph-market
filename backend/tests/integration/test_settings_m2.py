import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from app.modules.catalogue.permissions import provision_m2_permissions
from app.modules.identity.models import Role
from app.modules.settings.models import BusinessSettings
from app.modules.settings.service import update_settings
from tests.integration.m2_fixtures import isolated_m2_schema

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_settings_validation_and_audit(m2_session):
    db_session = m2_session
    settings = await db_session.scalar(
        select(BusinessSettings).where(BusinessSettings.id == 1)
    )
    assert settings is not None
    assert settings.price_update_mode == "approval"
    assert settings.default_markup_percentage == 0
    assert settings.standard_refund_percentage == 90
    with pytest.raises(ValueError):
        await update_settings(
            db_session, {"preorder_deposit_percentage": 49}, actor_id=None
        )
    assert settings.preorder_deposit_percentage == 50


@pytest.mark.asyncio
async def test_permission_provisioning_is_repeatable(m2_session):
    db_session = m2_session
    db_session.add_all(
        [Role(name="owner", permissions=[]), Role(name="worker", permissions=[])]
    )
    await db_session.commit()
    await provision_m2_permissions(db_session)
    await provision_m2_permissions(db_session)
    roles = (
        await db_session.scalars(select(Role).options(selectinload(Role.permissions)))
    ).all()
    codes = {
        role.name: {permission.code for permission in role.permissions}
        for role in roles
    }
    assert "settings.update" in codes["owner"]
    assert "settings.update" not in codes["worker"]
    assert "products.create" in codes["worker"]


@pytest.mark.asyncio
async def test_m2_schema_cleanup_after_failure(db_engine):
    with pytest.raises(RuntimeError, match="simulated failure"):
        async with isolated_m2_schema(db_engine):
            raise RuntimeError("simulated failure")
    async with db_engine.connect() as connection:
        for name in (
            "categories",
            "products",
            "product_variants",
            "product_images",
            "business_settings",
        ):
            assert (
                await connection.scalar(
                    text("SELECT to_regclass(:name)"), {"name": name}
                )
                is None
            )
