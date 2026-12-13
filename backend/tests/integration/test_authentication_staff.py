import asyncio

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

import app.db.models  # noqa: F401
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.identity.bootstrap import bootstrap_owner
from app.modules.identity.models import RefreshToken, Role, User
from app.modules.identity.router import rate_limiter

pytestmark = pytest.mark.asyncio
PASSWORD = "synthetic password 123"
ORIGIN = "https://test.example"


@pytest_asyncio.fixture
async def extended_schema(db_engine):
    tables = list(Base.metadata.sorted_tables)
    async with db_engine.begin() as connection:
        for table in tables:
            exists = await connection.scalar(
                text("SELECT to_regclass(:name)"), {"name": table.name}
            )
            if exists is not None:
                raise RuntimeError("Refusing to modify existing test tables")
        for table in tables:
            await connection.run_sync(table.create, checkfirst=False)
    try:
        yield
    finally:
        async with db_engine.begin() as connection:
            for table in reversed(tables):
                await connection.run_sync(table.drop, checkfirst=False)


@pytest_asyncio.fixture
async def auth_client(extended_schema, db_session_factory):
    config = Settings(jwt_secret="s" * 64, trusted_origins=[ORIGIN], _env_file=None)
    app = create_app(config)

    async def database():
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = database
    rate_limiter._failures.clear()
    async with db_session_factory() as session:
        await bootstrap_owner(
            session,
            full_name="Owner",
            username="owner",
            email="owner@example.test",
            password=PASSWORD,
        )
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Origin": ORIGIN},
    ) as client:
        yield client


async def sign_in(client):
    response = await client.post(
        "/api/v1/auth/login", json={"identifier": "OWNER", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


async def test_concurrent_bootstrap_creates_one_owner(
    extended_schema, db_session_factory
):
    async def attempt(number):
        async with db_session_factory() as session:
            try:
                await bootstrap_owner(
                    session,
                    full_name="Owner",
                    username=f"owner{number}",
                    email=f"owner{number}@example.test",
                    password=PASSWORD,
                )
                return "created"
            except RuntimeError as error:
                assert "already exists" in str(error)
                return "exists"

    assert sorted(await asyncio.gather(attempt(1), attempt(2))) == ["created", "exists"]


async def test_worker_cannot_manage_staff_and_inactive_login_is_rejected(auth_client):
    headers = await sign_in(auth_client)
    roles = (await auth_client.get("/api/v1/roles", headers=headers)).json()
    worker_role = next(role["id"] for role in roles if role["name"] == "worker")
    created = await auth_client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "Worker",
            "username": "worker",
            "email": "worker@example.test",
            "password": PASSWORD,
            "role_id": worker_role,
        },
    )
    assert created.status_code == 201
    signed_in = await auth_client.post(
        "/api/v1/auth/login", json={"identifier": "worker", "password": PASSWORD}
    )
    worker_headers = {"Authorization": "Bearer " + signed_in.json()["access_token"]}
    assert (
        await auth_client.get("/api/v1/users", headers=worker_headers)
    ).status_code == 403
    await auth_client.patch(
        "/api/v1/users/" + created.json()["id"] + "/status",
        headers=headers,
        json={"is_active": False, "reason": "Test"},
    )
    assert (
        await auth_client.post(
            "/api/v1/auth/login", json={"identifier": "worker", "password": PASSWORD}
        )
    ).status_code == 401


async def test_audit_redacts_nested_credentials_and_rolls_back(
    db_session, extended_schema
):
    from app.modules.audit.service import record_audit

    record = await record_audit(
        db_session,
        actor_type="system",
        action="test",
        entity_type="test",
        entity_id="1",
        new_values={"password": PASSWORD, "nested": {"token": "raw", "safe": 1}},
    )
    await db_session.flush()
    assert record.new_values == {"nested": {"safe": 1}}
    await db_session.rollback()
    assert not (await db_session.scalars(select(AuditLog))).all()
    await db_session.close()


async def test_bootstrap_rejects_second_owner(auth_client, db_session_factory):
    async with db_session_factory() as session:
        with pytest.raises(RuntimeError, match="already exists"):
            await bootstrap_owner(
                session,
                full_name="Second",
                username="second",
                email="second@example.test",
                password=PASSWORD,
            )


async def test_login_origin_failure_rate_limit_and_permissions(auth_client):
    response = await auth_client.post(
        "/api/v1/auth/login",
        headers={"Origin": "https://evil"},
        json={"identifier": "owner", "password": PASSWORD},
    )
    assert response.status_code == 403
    assert (await auth_client.get("/api/v1/users")).status_code == 401
    for _ in range(5):
        response = await auth_client.post(
            "/api/v1/auth/login", json={"identifier": "missing", "password": "invalid"}
        )
        assert response.status_code == 401
    assert (
        await auth_client.post(
            "/api/v1/auth/login", json={"identifier": "missing", "password": "invalid"}
        )
    ).status_code == 429


async def test_rotation_reuse_and_absolute_expiry(auth_client, db_session_factory):
    await sign_in(auth_client)
    original = auth_client.cookies.get("smh_refresh_token")
    async with db_session_factory() as session:
        expiry = await session.scalar(select(RefreshToken.expires_at))
    assert (await auth_client.post("/api/v1/auth/refresh")).status_code == 200
    async with db_session_factory() as session:
        tokens = (await session.scalars(select(RefreshToken))).all()
        assert len(tokens) == 2
        assert all(token.expires_at == expiry for token in tokens)
        assert sum(token.revoked_at is None for token in tokens) == 1
    response = await auth_client.post(
        "/api/v1/auth/refresh", headers={"Cookie": "smh_refresh_token=" + original}
    )
    assert response.status_code == 401
    async with db_session_factory() as session:
        assert not (
            await session.scalars(
                select(RefreshToken).where(RefreshToken.revoked_at.is_(None))
            )
        ).all()


async def test_concurrent_refresh(auth_client):
    await sign_in(auth_client)
    cookie = auth_client.cookies.get("smh_refresh_token")
    results = await asyncio.gather(
        *[
            auth_client.post(
                "/api/v1/auth/refresh",
                headers={"Cookie": "smh_refresh_token=" + cookie},
            )
            for _ in range(2)
        ]
    )
    assert sorted(response.status_code for response in results) == [200, 401]


@pytest.mark.parametrize("endpoint", ["logout", "logout-all", "change-password"])
async def test_session_invalidation(auth_client, endpoint):
    headers = await sign_in(auth_client)
    body = {"current_password": PASSWORD, "new_password": "replacement password 123"}
    response = await auth_client.post(
        "/api/v1/auth/" + endpoint,
        headers=headers,
        json=body if endpoint == "change-password" else None,
    )
    assert response.status_code == 204, response.text
    assert (
        await auth_client.get("/api/v1/auth/me", headers=headers)
    ).status_code == 401


async def test_worker_management_owner_protection_and_audit(
    auth_client, db_session_factory
):
    headers = await sign_in(auth_client)
    roles = (await auth_client.get("/api/v1/roles", headers=headers)).json()
    role_ids = {role["name"]: role["id"] for role in roles}
    payload = {
        "full_name": "Worker",
        "username": "worker",
        "email": "worker@example.test",
        "password": PASSWORD,
        "role_id": role_ids["owner"],
    }
    assert (
        await auth_client.post("/api/v1/users", headers=headers, json=payload)
    ).status_code == 403
    payload["role_id"] = role_ids["worker"]
    response = await auth_client.post("/api/v1/users", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    worker_id = response.json()["id"]
    response = await auth_client.patch(
        f"/api/v1/users/{worker_id}/role",
        headers=headers,
        json={"role_id": role_ids["owner"]},
    )
    assert response.status_code == 403
    response = await auth_client.patch(
        f"/api/v1/users/{worker_id}/status",
        headers=headers,
        json={"is_active": False, "reason": "Test"},
    )
    assert response.status_code == 200, response.text
    async with db_session_factory() as session:
        records = (await session.scalars(select(AuditLog))).all()
        assert {"auth.login", "users.create", "users.change_status"} <= {
            r.action for r in records
        }
        assert PASSWORD not in str([(r.old_values, r.new_values) for r in records])
        assert (
            len(
                (
                    await session.scalars(
                        select(User).join(Role).where(Role.name == "owner")
                    )
                ).all()
            )
            == 1
        )
