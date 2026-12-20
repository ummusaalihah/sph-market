from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_public_whatsapp_tracks_owner_settings(m2_session):
    app = create_app(Settings(_env_file=None, jwt_secret="s" * 40))
    owner = User(
        username="contact-owner",
        full_name="Owner",
        email="contact@example.test",
        password_hash="unused",
        password_changed_at=datetime.now(UTC),
        role=Role(name="owner", permissions=[]),
    )
    m2_session.add(owner)
    await m2_session.flush()

    async def db():
        yield m2_session

    async def user():
        return owner

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[current_user] = user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver/api/v1/"
    ) as client:
        initial = (await client.get("store/config")).json()
        assert initial["whatsapp_number"] == "2347047910399"
        assert "default_markup_percentage" not in initial
        body = {"whatsapp_number": "+12025550123"}
        assert (await client.patch("admin/settings", json=body)).status_code == 403
        owner.role.permissions.append(Permission(code="settings.update"))
        for invalid in (
            "",
            "08012345678",
            "https://example.test",
            "+12025550123?text=x",
        ):
            response = await client.patch(
                "admin/settings", json={"whatsapp_number": invalid}
            )
            assert response.status_code == 422
        saved = await client.patch("admin/settings", json=body)
        assert saved.status_code == 200
        assert saved.json()["whatsapp_number"] == body["whatsapp_number"]
        assert (await client.get("store/config")).json()[
            "whatsapp_number"
        ] == "12025550123"
