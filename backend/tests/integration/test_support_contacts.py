from datetime import UTC, datetime

import pytest
from fastapi import Request
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app
from app.modules.identity.models import Role, User
from app.modules.orders.router import store_configuration
from app.modules.settings.schemas import SettingsPatch
from app.modules.settings.service import update_settings

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_store_support_is_separate_from_owner(m2_session):
    app = create_app(Settings(_env_file=None, jwt_secret="q" * 40))
    request = Request({"type": "http", "app": app})
    before = await store_configuration(request, m2_session)
    assert before["support_email"] == "support@sphmarket.com"
    owner = User(
        username="support-owner",
        full_name="Owner",
        email="support-owner@example.test",
        password_hash="unused",
        password_changed_at=datetime.now(UTC),
        role=Role(name="owner"),
    )
    m2_session.add(owner)
    await m2_session.flush()
    patch = SettingsPatch(
        whatsapp_bot_number="+12025550123", support_email="help@example.com"
    )
    await update_settings(
        m2_session, patch.model_dump(exclude_unset=True), actor_id=owner.id
    )
    after = await store_configuration(request, m2_session)
    assert after["whatsapp_number"] == before["whatsapp_number"]
    assert after["whatsapp_bot_number"] == "12025550123"
    assert after["support_email"] == "help@example.com"


@pytest.mark.parametrize(
    "patch",
    [
        {"support_email": "test@example.com?bcc=other@example.com"},
        {"support_email": "no-domain"},
        {"whatsapp_bot_number": "0"},
        {"whatsapp_bot_number": "https://example.com"},
    ],
)
def test_invalid_public_contacts(patch):
    with pytest.raises(ValidationError):
        SettingsPatch(**patch)
