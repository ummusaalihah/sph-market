from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db.base import Base
from app.modules.audit.models import AuditLog
from app.modules.customers.models import Customer
from app.modules.identity.models import RefreshToken, Role, User

pytestmark = pytest.mark.asyncio

EXTENDED_TABLE_NAMES = (
    "roles",
    "users",
    "customers",
    "refresh_tokens",
    "audit_logs",
)
DIRECT_ROLE_ID = UUID("20000000-0000-0000-0000-000000000001")
DIRECT_USER_ID = UUID("20000000-0000-0000-0000-000000000002")
ACTIVE_SESSION_INDEX_NAME = "uq_refresh_tokens_active_session"


def _extended_tables():
    tables = {
        table.name: table
        for table in Base.metadata.sorted_tables
        if table.name in EXTENDED_TABLE_NAMES
    }
    missing = set(EXTENDED_TABLE_NAMES) - tables.keys()
    if missing:
        raise RuntimeError(f"Extended metadata is missing tables: {sorted(missing)}")
    return [tables[name] for name in EXTENDED_TABLE_NAMES]


@pytest_asyncio.fixture
async def extended_schema(db_engine: AsyncEngine):
    tables = _extended_tables()
    created_tables = []
    table_list = ", ".join(f"'{name}'" for name in EXTENDED_TABLE_NAMES)

    async with db_engine.begin() as connection:
        existing = await connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema() "
                f"AND table_name IN ({table_list})"
            )
        )
        existing_names = {row.table_name for row in existing}
        if existing_names:
            raise RuntimeError(
                "Refusing to modify pre-existing extended tables: "
                f"{sorted(existing_names)}"
            )

        for table in tables:
            await connection.run_sync(table.create, checkfirst=False)
            created_tables.append(table)

    try:
        yield
    finally:
        async with db_engine.begin() as connection:
            for table in reversed(created_tables):
                await connection.run_sync(table.drop, checkfirst=False)


@pytest_asyncio.fixture
async def identity_session(extended_schema, db_engine: AsyncEngine):
    async with db_engine.connect() as connection:
        transaction = await connection.begin()
        session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
            autoflush=False,
        )
        try:
            yield session
        finally:
            await session.close()
            if transaction.is_active:
                await transaction.rollback()


def _driver_error(error):
    driver_error = error.value.orig
    while getattr(driver_error, "orig", None) is not None:
        driver_error = driver_error.orig
    return driver_error


def _assert_pg_error(error, sqlstates: set[str]) -> None:
    driver_error = _driver_error(error)
    assert getattr(driver_error, "sqlstate", None) in sqlstates


def _assert_constraint_error(error, sqlstate: str) -> None:
    _assert_pg_error(error, {sqlstate})
    assert getattr(_driver_error(error), "constraint_name", None)


def make_role() -> Role:
    return Role(name="worker", description="Synthetic test role")


def make_user(role: Role) -> User:
    return User(
        full_name="Synthetic Worker",
        username="synthetic-worker",
        email="worker@example.test",
        password_hash="synthetic-password-hash",
        role=role,
        password_changed_at=datetime.now(UTC),
    )


def make_refresh_token(user_id: UUID, session_id: UUID) -> RefreshToken:
    return RefreshToken(
        user_id=user_id,
        token_hash=sha256(uuid4().bytes).hexdigest(),
        session_id=session_id,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )


def make_customer(
    *,
    user_id: UUID | None = None,
    phone_number: str = "+2348012345678",
    email: str = "customer@example.test",
) -> Customer:
    return Customer(
        user_id=user_id,
        full_name="Synthetic Customer",
        phone_number=phone_number,
        email=email,
    )


async def add_user(identity_session: AsyncSession) -> User:
    role = make_role()
    user = make_user(role)
    identity_session.add(user)
    await identity_session.flush()
    return user


async def test_refresh_token_can_be_created(identity_session: AsyncSession) -> None:
    user = await add_user(identity_session)
    token = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000001"))
    identity_session.add(token)
    await identity_session.flush()

    assert token.id is not None
    assert await identity_session.scalar(
        text("SELECT count(*) FROM refresh_tokens WHERE id = :id"),
        {"id": token.id},
    ) == 1
    metadata = (
        await identity_session.execute(
            text(
                "SELECT replaced_by_id, user_agent, ip_address, revoked_at, "
                "revocation_reason FROM refresh_tokens WHERE id = :id"
            ),
            {"id": token.id},
        )
    ).one()
    assert metadata.replaced_by_id is None
    assert metadata.user_agent is None
    assert metadata.ip_address is None
    assert metadata.revoked_at is None
    assert metadata.revocation_reason is None


async def test_refresh_token_rejects_duplicate_token_hash(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    first = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000001"))
    second = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000002"))
    second.token_hash = first.token_hash
    identity_session.add_all([first, second])
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23505")


async def test_refresh_token_rejects_nonexistent_user(
    identity_session: AsyncSession,
) -> None:
    token = make_refresh_token(
        UUID("30000000-0000-0000-0000-000000000010"),
        UUID("30000000-0000-0000-0000-000000000011"),
    )
    identity_session.add(token)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23503")


async def test_refresh_token_rejects_nonexistent_replacement(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    token = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000012"))
    token.replaced_by_id = UUID("30000000-0000-0000-0000-000000000013")
    identity_session.add(token)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23503")


async def test_refresh_token_allows_only_one_unrevoked_token_per_session(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    session_id = UUID("30000000-0000-0000-0000-000000000014")
    identity_session.add_all(
        [
            make_refresh_token(user.id, session_id),
            make_refresh_token(user.id, session_id),
        ]
    )
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23505")
    assert _driver_error(error).constraint_name == ACTIVE_SESSION_INDEX_NAME


async def test_refresh_token_allows_replacement_after_revocation(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    session_id = UUID("30000000-0000-0000-0000-000000000015")
    previous = make_refresh_token(user.id, session_id)
    identity_session.add(previous)
    await identity_session.flush()
    previous.revoked_at = datetime.now(UTC)
    await identity_session.flush()
    replacement = make_refresh_token(user.id, session_id)
    identity_session.add(replacement)
    await identity_session.flush()
    previous.replaced_by_id = replacement.id
    await identity_session.flush()

    persisted = (
        await identity_session.execute(
            text(
                "SELECT revoked_at, replaced_by_id FROM refresh_tokens "
                "WHERE id = :id"
            ),
            {"id": previous.id},
        )
    ).one()
    unrevoked_count = await identity_session.scalar(
        text(
            "SELECT count(*) FROM refresh_tokens "
            "WHERE session_id = :session_id AND revoked_at IS NULL"
        ),
        {"session_id": session_id},
    )
    total_count = await identity_session.scalar(
        text("SELECT count(*) FROM refresh_tokens WHERE session_id = :session_id"),
        {"session_id": session_id},
    )
    assert persisted.revoked_at is not None
    assert persisted.replaced_by_id == replacement.id
    assert unrevoked_count == 1
    assert total_count == 2


async def test_refresh_token_allows_independent_sessions_for_one_user(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    identity_session.add_all(
        [
            make_refresh_token(
                user.id, UUID("30000000-0000-0000-0000-000000000016")
            ),
            make_refresh_token(
                user.id, UUID("30000000-0000-0000-0000-000000000017")
            ),
        ]
    )
    await identity_session.flush()
    assert await identity_session.scalar(
        text("SELECT count(*) FROM refresh_tokens WHERE user_id = :user_id"),
        {"user_id": user.id},
    ) == 2


async def test_refresh_token_preserves_revoked_history_and_nullable_metadata(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    token = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000018"))
    token.user_agent = "synthetic-agent"
    token.ip_address = "192.0.2.10"
    token.revoked_at = datetime.now(UTC)
    token.revocation_reason = "test-revocation"
    identity_session.add(token)
    await identity_session.flush()
    row = (
        await identity_session.execute(
            text(
                "SELECT user_agent, host(ip_address) AS ip_address, "
                "revoked_at, revocation_reason "
                "FROM refresh_tokens WHERE id = :id"
            ),
            {"id": token.id},
        )
    ).one()
    assert row.user_agent == "synthetic-agent"
    assert row.ip_address == "192.0.2.10"
    assert row.revoked_at is not None
    assert row.revocation_reason == "test-revocation"


async def test_refresh_token_rejects_duplicate_replaced_by_id(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    replacement = make_refresh_token(
        user.id, UUID("30000000-0000-0000-0000-000000000019")
    )
    first = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000020"))
    second = make_refresh_token(user.id, UUID("30000000-0000-0000-0000-000000000021"))
    identity_session.add(replacement)
    await identity_session.flush()
    first.replaced_by_id = replacement.id
    second.replaced_by_id = replacement.id
    identity_session.add_all([first, second])
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23505")


async def test_customer_can_exist_without_authentication_account(
    identity_session: AsyncSession,
) -> None:
    customer = make_customer()
    identity_session.add(customer)
    await identity_session.flush()
    assert await identity_session.scalar(
        text("SELECT user_id FROM customers WHERE id = :id"), {"id": customer.id}
    ) is None


async def test_customer_can_link_to_existing_user(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    customer = make_customer(user_id=user.id)
    identity_session.add(customer)
    await identity_session.flush()
    assert await identity_session.scalar(
        text("SELECT user_id FROM customers WHERE id = :id"), {"id": customer.id}
    ) == user.id


async def test_customer_rejects_duplicate_phone_number(
    identity_session: AsyncSession,
) -> None:
    identity_session.add_all(
        [make_customer(), make_customer(email="other@example.test")]
    )
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23505")


async def test_customer_allows_duplicate_email_addresses(
    identity_session: AsyncSession,
) -> None:
    first = make_customer(phone_number="+2348012345678")
    second = make_customer(phone_number="+2348012345679")
    second.email = first.email
    identity_session.add_all([first, second])
    await identity_session.flush()


async def test_customer_rejects_duplicate_user_link(
    identity_session: AsyncSession,
) -> None:
    user = await add_user(identity_session)
    identity_session.add_all(
        [
            make_customer(user_id=user.id),
            make_customer(user_id=user.id, phone_number="+2348012345679"),
        ]
    )
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23505")


async def test_customer_rejects_nonexistent_user(
    identity_session: AsyncSession,
) -> None:
    customer = make_customer(
        user_id=UUID("30000000-0000-0000-0000-000000000022")
    )
    identity_session.add(customer)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23503")


async def test_customer_verifies_timestamps(identity_session: AsyncSession) -> None:
    customer = make_customer()
    identity_session.add(customer)
    await identity_session.flush()
    created_at, updated_at = (
        await identity_session.execute(
            text("SELECT created_at, updated_at FROM customers WHERE id = :id"),
            {"id": customer.id},
        )
    ).one()
    assert created_at is not None
    assert updated_at is not None


async def _audit_prerequisites(identity_session: AsyncSession) -> tuple[User, Customer]:
    user = await add_user(identity_session)
    customer = make_customer(phone_number="+2348012345679")
    identity_session.add(customer)
    await identity_session.flush()
    return user, customer


async def test_audit_log_accepts_user_actor(identity_session: AsyncSession) -> None:
    user, _ = await _audit_prerequisites(identity_session)
    audit = AuditLog(
        actor_id=user.id,
        actor_type="user",
        action="user.updated",
        entity_type="users",
        entity_id=str(user.id),
    )
    identity_session.add(audit)
    await identity_session.flush()
    assert audit.id is not None


async def test_audit_log_accepts_customer_actor(identity_session: AsyncSession) -> None:
    _, customer = await _audit_prerequisites(identity_session)
    audit = AuditLog(
        customer_actor_id=customer.id,
        actor_type="customer",
        action="customer.updated",
        entity_type="customers",
        entity_id=str(customer.id),
    )
    identity_session.add(audit)
    await identity_session.flush()


async def test_audit_log_accepts_system_actor(identity_session: AsyncSession) -> None:
    audit = AuditLog(
        actor_type="system",
        action="nightly.cleanup",
        entity_type="settings",
        entity_id="1",
    )
    identity_session.add(audit)
    await identity_session.flush()


async def test_audit_log_rejects_unsupported_actor_type(
    identity_session: AsyncSession,
) -> None:
    audit = AuditLog(
        actor_type="unsupported",
        action="invalid.actor",
        entity_type="users",
        entity_id="1",
    )
    identity_session.add(audit)
    with pytest.raises(DBAPIError) as error:
        await identity_session.flush()
    _assert_pg_error(error, {"22P02", "23514"})


async def test_audit_log_rejects_missing_required_actor_reference(
    identity_session: AsyncSession,
) -> None:
    audit = AuditLog(
        actor_type="user",
        action="user.updated",
        entity_type="users",
        entity_id="1",
    )
    identity_session.add(audit)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23514")


async def test_audit_log_rejects_conflicting_actor_references(
    identity_session: AsyncSession,
) -> None:
    user, customer = await _audit_prerequisites(identity_session)
    audit = AuditLog(
        actor_id=user.id,
        customer_actor_id=customer.id,
        actor_type="user",
        action="user.updated",
        entity_type="users",
        entity_id="1",
    )
    identity_session.add(audit)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23514")


async def test_audit_log_rejects_nonexistent_actor_references(
    identity_session: AsyncSession,
) -> None:
    audit = AuditLog(
        actor_id=UUID("30000000-0000-0000-0000-000000000023"),
        actor_type="user",
        action="user.updated",
        entity_type="users",
        entity_id="1",
    )
    identity_session.add(audit)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_constraint_error(error, "23503")


async def test_audit_log_supports_uuid_and_integer_entity_identifiers(
    identity_session: AsyncSession,
) -> None:
    user, _ = await _audit_prerequisites(identity_session)
    uuid_entity = str(UUID("40000000-0000-0000-0000-000000000001"))
    identity_session.add_all(
        [
            AuditLog(
                actor_id=user.id,
                actor_type="user",
                action="entity.created",
                entity_type="orders",
                entity_id=uuid_entity,
            ),
            AuditLog(
                actor_type="system",
                action="settings.updated",
                entity_type="business_settings",
                entity_id="1",
            ),
        ]
    )
    await identity_session.flush()
    values = (
        await identity_session.execute(
            text(
                "SELECT entity_id FROM audit_logs "
                "WHERE entity_type IN ('orders', 'business_settings') "
                "ORDER BY entity_type"
            )
        )
    ).scalars().all()
    assert values == ["1", uuid_entity]


async def test_audit_log_preserves_json_values_and_creation_timestamp(
    identity_session: AsyncSession,
) -> None:
    audit = AuditLog(
        actor_type="system",
        action="product.updated",
        entity_type="products",
        entity_id=str(UUID("40000000-0000-0000-0000-000000000002")),
        old_values={"is_active": False, "name": "Old"},
        new_values={"is_active": True, "name": "New"},
        description="Synthetic audit event",
        request_id="request-test-001",
    )
    identity_session.add(audit)
    await identity_session.flush()
    row = (
        await identity_session.execute(
            text(
                "SELECT old_values, new_values, created_at "
                "FROM audit_logs WHERE id = :id"
            ),
            {"id": audit.id},
        )
    ).one()
    assert row.old_values == {"is_active": False, "name": "Old"}
    assert row.new_values == {"is_active": True, "name": "New"}
    assert row.created_at is not None
