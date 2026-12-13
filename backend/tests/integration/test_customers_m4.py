from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.customers.schemas import CustomerContact
from app.modules.customers.service import find_or_create_guest
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.orders.permissions import provision_m4_permissions

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_guest_identity_reuses_phone_without_overwriting_profile(m2_session):
    first = CustomerContact(
        full_name="Ada Obi", phone_number="08031234567", email="ada@example.com"
    )
    customer = await find_or_create_guest(m2_session, first)
    assert customer.phone_number == "+2348031234567"

    again = CustomerContact(
        full_name="Different Name",
        phone_number="+234 803 123 4567",
        email="different@example.com",
    )
    same = await find_or_create_guest(m2_session, again)
    assert same.id == customer.id
    assert same.full_name == "Ada Obi"
    assert same.email == "ada@example.com"


@pytest.mark.asyncio
async def test_customer_and_order_admin_routes_require_permissions(m2_session):
    session = m2_session
    role = Role(name="worker", permissions=[])
    user = User(
        full_name="Worker",
        username="m4-worker",
        email="worker@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=datetime.now(UTC),
    )
    session.add(user)
    await session.flush()
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )

    async def db_override():
        yield session

    app.dependency_overrides[get_db] = db_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await client.get("/api/v1/customers")).status_code == 401
        assert (await client.get("/api/v1/admin/orders")).status_code == 401

        async def user_override():
            return user

        app.dependency_overrides[current_user] = user_override
        assert (await client.get("/api/v1/customers")).status_code == 403
        assert (await client.get("/api/v1/admin/orders")).status_code == 403
        role.permissions.extend(
            [Permission(code="customers.read"), Permission(code="orders.read")]
        )
        assert (await client.get("/api/v1/customers")).status_code == 200
        assert (await client.get("/api/v1/admin/orders")).status_code == 200


@pytest.mark.asyncio
async def test_m4_permission_provisioning_is_idempotent(m2_session):
    session = m2_session
    session.add_all([Role(name="owner"), Role(name="worker")])
    await session.commit()
    await provision_m4_permissions(session)
    await provision_m4_permissions(session)
    roles = (
        await session.scalars(select(Role).options(selectinload(Role.permissions)))
    ).all()
    by_role = {
        role.name: {permission.code for permission in role.permissions}
        for role in roles
    }
    assert "orders.cancel.paid" in by_role["owner"]
    assert "orders.cancel.paid" not in by_role["worker"]
    assert "orders.create" in by_role["owner"] & by_role["worker"]
