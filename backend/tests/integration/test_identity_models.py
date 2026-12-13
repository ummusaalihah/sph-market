from datetime import UTC, datetime
from uuid import UUID

import pytest
import pytest_asyncio
from app.modules.identity.models import Permission, Role, User
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.db.base import Base

pytestmark = pytest.mark.asyncio

IDENTITY_TABLE_NAMES = ("roles", "permissions", "role_permissions", "users")
DIRECT_ROLE_ID = UUID("10000000-0000-0000-0000-000000000001")
DIRECT_USER_ROLE_ID = UUID("10000000-0000-0000-0000-000000000002")
DIRECT_USER_ID = UUID("10000000-0000-0000-0000-000000000003")


def _identity_tables():
    tables = {
        table.name: table
        for table in Base.metadata.sorted_tables
        if table.name in IDENTITY_TABLE_NAMES
    }
    missing = set(IDENTITY_TABLE_NAMES) - tables.keys()
    if missing:
        raise RuntimeError(f"Identity metadata is missing tables: {sorted(missing)}")
    return [tables[name] for name in IDENTITY_TABLE_NAMES]


@pytest_asyncio.fixture
async def identity_schema(
    db_engine: AsyncEngine,
):
    """Create and remove only fresh identity tables for this test."""
    tables = _identity_tables()
    created_tables = []

    async with db_engine.begin() as connection:
        existing = await connection.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema() "
                "AND table_name IN (" + ", ".join(
                    f"'{name}'" for name in IDENTITY_TABLE_NAMES
                ) + ")"
            ),
        )
        existing_names = {row.table_name for row in existing}
        if existing_names:
            raise RuntimeError(
                "Refusing to modify pre-existing identity tables: "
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
async def identity_session(
    identity_schema, db_engine: AsyncEngine
):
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


def _assert_postgres_integrity_error(
    error: pytest.ExceptionInfo[IntegrityError], sqlstate: str
) -> None:
    wrapped_error = error.value
    driver_error = wrapped_error.orig
    while getattr(driver_error, "orig", None) is not None:
        driver_error = driver_error.orig
    assert getattr(driver_error, "sqlstate", None) == sqlstate
    assert getattr(driver_error, "constraint_name", None)


def make_role(name: str = "worker") -> Role:
    return Role(name=name, description="Synthetic test role")


def make_permission(code: str = "catalogue.read") -> Permission:
    return Permission(code=code, description="Synthetic test permission")


def make_user(
    role: Role,
    *,
    username: str = "AdaWorker",
    email: str = "ada@example.test",
) -> User:
    return User(
        full_name="Ada Worker",
        username=username,
        email=email,
        password_hash="synthetic-password-hash",
        role=role,
        password_changed_at=datetime.now(UTC),
    )


async def test_role_can_be_created_with_defaults_and_timestamps(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    identity_session.add(role)
    await identity_session.flush()

    assert role.id is not None
    assert role.is_system_role is False
    assert role.created_at is not None
    assert role.updated_at is not None


async def test_role_defaults_work_through_direct_sql(
    identity_session: AsyncSession
) -> None:
    result = await identity_session.execute(
        text(
            "INSERT INTO roles (id, name) VALUES (:id, :name) "
            "RETURNING is_system_role, created_at, updated_at"
        ),
        {"id": DIRECT_ROLE_ID, "name": "direct-role"},
    )
    is_system_role, created_at, updated_at = result.one()

    assert is_system_role is False
    assert created_at is not None
    assert updated_at is not None


async def test_role_name_must_be_unique(
    identity_session: AsyncSession
) -> None:
    identity_session.add_all([make_role("owner"), make_role("owner")])
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_postgres_integrity_error(error, "23505")


async def test_permission_can_be_created(
    identity_session: AsyncSession
) -> None:
    permission = make_permission()
    identity_session.add(permission)
    await identity_session.flush()
    assert permission.id is not None


async def test_permission_code_must_be_unique(
    identity_session: AsyncSession
) -> None:
    identity_session.add_all(
        [make_permission("orders.read"), make_permission("orders.read")]
    )
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_postgres_integrity_error(error, "23505")


async def test_user_can_be_created_with_defaults_and_timestamps(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    user = make_user(role)
    identity_session.add(user)
    await identity_session.flush()

    assert user.id is not None
    assert user.is_active is True
    assert user.token_version == 1
    assert user.created_at is not None
    assert user.updated_at is not None


async def test_user_defaults_work_through_direct_sql(
    identity_session: AsyncSession
) -> None:
    role_result = await identity_session.execute(
        text("INSERT INTO roles (id, name) VALUES (:id, :name) RETURNING id"),
        {"id": DIRECT_USER_ROLE_ID, "name": "direct-user-role"},
    )
    role_id = role_result.scalar_one()
    await identity_session.execute(
        text(
            "INSERT INTO users "
            "(id, full_name, username, email, password_hash, role_id, "
            "password_changed_at) VALUES (:id, :full_name, :username, :email, "
            ":password_hash, :role_id, :changed)"
        ),
        {
            "id": DIRECT_USER_ID,
            "full_name": "Direct User",
            "username": "direct-user",
            "email": "direct@example.test",
            "password_hash": "synthetic-password-hash",
            "role_id": role_id,
            "changed": datetime.now(UTC),
        },
    )
    result = await identity_session.execute(
        text(
            "SELECT is_active, token_version, created_at, updated_at "
            "FROM users WHERE username = :username"
        ),
        {"username": "direct-user"},
    )
    is_active, token_version, created_at, updated_at = result.one()

    assert is_active is True
    assert token_version == 1
    assert created_at is not None
    assert updated_at is not None


async def test_username_uniqueness_is_case_insensitive(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    identity_session.add_all(
        [
            make_user(role, username="CaseUser", email="one@example.test"),
            make_user(role, username="caseuser", email="two@example.test"),
        ]
    )
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_postgres_integrity_error(error, "23505")


async def test_email_uniqueness_is_case_insensitive(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    identity_session.add_all(
        [
            make_user(role, username="first-user", email="Case@Example.test"),
            make_user(role, username="second-user", email="case@example.test"),
        ]
    )
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_postgres_integrity_error(error, "23505")


async def test_user_rejects_nonexistent_role_reference(
    identity_session: AsyncSession
) -> None:
    user = User(
        full_name="Orphan User",
        username="orphan-user",
        email="orphan@example.test",
        password_hash="synthetic-password-hash",
        role_id=UUID("00000000-0000-0000-0000-000000000001"),
        password_changed_at=datetime.now(UTC),
    )
    identity_session.add(user)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_postgres_integrity_error(error, "23503")


@pytest.mark.parametrize("token_version", [0, -1])
async def test_user_rejects_non_positive_token_version(
    identity_session: AsyncSession, token_version: int
) -> None:
    role = make_role()
    user = make_user(role)
    user.token_version = token_version
    identity_session.add(user)
    with pytest.raises(IntegrityError) as error:
        await identity_session.flush()
    _assert_postgres_integrity_error(error, "23514")


async def test_role_can_have_multiple_permissions(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    role.permissions.extend(
        [make_permission("catalogue.read"), make_permission("catalogue.write")]
    )
    identity_session.add(role)
    await identity_session.flush()
    result = await identity_session.execute(
        text(
            "SELECT p.code FROM permissions AS p "
            "JOIN role_permissions AS rp ON rp.permission_id = p.id "
            "WHERE rp.role_id = :role_id ORDER BY p.code"
        ),
        {"role_id": role.id},
    )
    assert result.scalars().all() == ["catalogue.read", "catalogue.write"]


async def test_permission_can_be_assigned_to_multiple_roles(
    identity_session: AsyncSession
) -> None:
    permission = make_permission()
    first_role = make_role("owner")
    second_role = make_role("worker")
    first_role.permissions.append(permission)
    second_role.permissions.append(permission)
    identity_session.add_all([first_role, second_role])
    await identity_session.flush()
    result = await identity_session.execute(
        text(
            "SELECT r.name FROM roles AS r "
            "JOIN role_permissions AS rp ON rp.role_id = r.id "
            "WHERE rp.permission_id = :permission_id ORDER BY r.name"
        ),
        {"permission_id": permission.id},
    )
    assert result.scalars().all() == ["owner", "worker"]


async def test_duplicate_role_permission_association_is_rejected(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    permission = make_permission()
    identity_session.add_all([role, permission])
    await identity_session.flush()
    association = text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "VALUES (:role_id, :permission_id)"
    )
    params = {"role_id": role.id, "permission_id": permission.id}
    await identity_session.execute(association, params)
    with pytest.raises(IntegrityError) as error:
        await identity_session.execute(association, params)
    _assert_postgres_integrity_error(error, "23505")


async def test_removing_role_permission_association_preserves_entities(
    identity_session: AsyncSession
) -> None:
    role = make_role()
    permission = make_permission()
    role.permissions.append(permission)
    identity_session.add(role)
    await identity_session.flush()

    role.permissions.remove(permission)
    await identity_session.flush()

    association_count = await identity_session.scalar(
        text(
            "SELECT count(*) FROM role_permissions "
            "WHERE role_id = :role_id AND permission_id = :permission_id"
        ),
        {"role_id": role.id, "permission_id": permission.id},
    )
    entity_counts = await identity_session.execute(
        text(
            "SELECT "
            "(SELECT count(*) FROM roles WHERE id = :role_id), "
            "(SELECT count(*) FROM permissions WHERE id = :permission_id)"
        ),
        {"role_id": role.id, "permission_id": permission.id},
    )

    assert association_count == 0
    assert entity_counts.one() == (1, 1)
