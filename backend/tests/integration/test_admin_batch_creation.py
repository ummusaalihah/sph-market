from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_batch_creation_generates_unique_reference_and_rejects_impossible_arrival(
    m2_session,
):
    owner = User(
        full_name="Batch owner",
        username="batch-owner",
        email="batch-owner@example.test",
        password_hash="unused",
        role=Role(name="batch-owner", permissions=[Permission(code="batches.create")]),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(owner)
    await m2_session.flush()
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )

    async def db_override():
        yield m2_session

    async def user_override():
        return owner

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    closes = datetime.now(UTC) + timedelta(days=2)
    body = {
        "name": "December air",
        "shipping_method": "air",
        "closes_at": closes.isoformat(),
        "estimated_arrival_at": (closes + timedelta(days=7)).isoformat(),
    }
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        first = await client.post("/api/v1/admin/batches", json=body)
        second = await client.post("/api/v1/admin/batches", json=body)
        invalid = await client.post(
            "/api/v1/admin/batches",
            json={
                **body,
                "estimated_arrival_at": (closes - timedelta(days=1)).isoformat(),
            },
        )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["reference"].startswith("B-")
    assert second.json()["reference"] != first.json()["reference"]
    assert invalid.status_code == 422
