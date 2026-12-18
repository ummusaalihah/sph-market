from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_audit_filters_show_actor_and_redact_legacy_sensitive_values(m2_session):
    owner = User(
        full_name="Ada Owner", username="ada-owner", email="ada-owner@example.test",
        password_hash="unused", role=Role(name="owner", permissions=[Permission(code="audit_logs.read")]),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(owner)
    await m2_session.flush()
    when = datetime(2026, 12, 15, 23, 30, tzinfo=UTC)
    m2_session.add_all([
        AuditLog(actor_type="user", actor_id=owner.id, action="inventory.adjust",
                 entity_type="variants", entity_id="variant-one", old_values={"quantity": 1, "api_secret": "legacy"},
                 new_values={"quantity": 2}, request_id="request-one", created_at=when),
        AuditLog(actor_type="user", actor_id=owner.id, action="auth.login",
                 entity_type="users", entity_id=str(owner.id), created_at=when),
    ])
    await m2_session.flush()
    app = create_app(Settings(database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None))

    async def db_override():
        yield m2_session

    async def user_override():
        return owner

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        business = await client.get("/api/v1/admin/audit-logs?scope=business&actor=Ada&start_date=2026-12-16&end_date=2026-12-16")
        security = await client.get("/api/v1/admin/audit-logs?scope=security")
        invalid = await client.get("/api/v1/admin/audit-logs?scope=unknown")
    assert business.status_code == 200, business.text
    assert business.json()["total"] == 1
    row = business.json()["items"][0]
    assert row["actor_name"] == "Ada Owner"
    assert row["actor_role"] == "owner"
    assert row["old_values"] == {"quantity": 1}
    assert security.json()["total"] == 1
    assert security.json()["items"][0]["action"] == "auth.login"
    assert invalid.status_code == 422
