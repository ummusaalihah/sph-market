import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.core.config import Settings

EXPECTED_TABLES = {
    "users",
    "roles",
    "permissions",
    "role_permissions",
    "refresh_tokens",
    "customers",
    "audit_logs",
    "categories",
    "products",
    "product_variants",
    "product_images",
    "business_settings",
    "currency_settings",
    "exchange_rates",
    "procurement_batches",
    "moq_campaigns",
    "incoming_stock",
    "purchase_offers",
    "checkout_requests",
    "orders",
    "order_items",
    "public_rate_limits",
    "payments",
    "payment_initializations",
    "payment_webhook_inbox",
    "procurement_lines",
    "procurement_receipts",
    "refunds",
    "refund_transactions",
    "order_rollovers",
    "notifications",
    "order_costs",
    "whatsapp_conversations",
    "whatsapp_messages",
    "whatsapp_handoffs",
}
BACKEND_ROOT = Path(__file__).parents[2]


def test_central_model_registration_contains_all_expected_tables() -> None:
    import app.db.models  # noqa: F401
    from app.db.base import Base

    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert all(
        table.metadata is Base.metadata for table in Base.metadata.tables.values()
    )


def test_central_model_registration_resolves_all_foreign_keys() -> None:
    import app.db.models  # noqa: F401
    from app.db.base import Base

    for table in Base.metadata.tables.values():
        for foreign_key in table.foreign_keys:
            assert foreign_key.target_fullname.split(".", 1)[0] in Base.metadata.tables
            assert foreign_key.column.table.metadata is Base.metadata


def test_model_registration_is_verified_in_a_fresh_python_process() -> None:
    script = """
import json
from app.db.base import Base
import app.db.models
print(json.dumps(sorted(Base.metadata.tables)))
"""
    process = subprocess.run(
        [sys.executable, "-c", script],
        cwd=BACKEND_ROOT,
        env={**os.environ, "PYTHONPATH": str(BACKEND_ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert process.returncode == 0, process.stderr
    assert set(json.loads(process.stdout)) == EXPECTED_TABLES


def migration_settings(**overrides: str) -> Settings:
    values = {
        "database_url": "postgresql+asyncpg://dev_user:secret@localhost/sph_market_dev",
        "test_database_url": (
            "postgresql+asyncpg://sph_market_test_user:secret@localhost/"
            "sph_market_test"
        ),
    }
    values.update(overrides)
    return Settings(**values, _env_file=None)


def test_normal_migration_mode_selects_database_url() -> None:
    from app.db.migration_config import resolve_database_url

    settings = migration_settings()

    assert resolve_database_url(settings, mode="normal") == settings.database_url


def test_explicit_test_mode_selects_test_database_url() -> None:
    from app.db.migration_config import resolve_database_url

    settings = migration_settings()

    assert resolve_database_url(settings, mode="test") == settings.test_database_url


def test_missing_database_url_is_rejected_in_normal_mode() -> None:
    from app.db.migration_config import resolve_database_url

    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        resolve_database_url(migration_settings(database_url=""), mode="normal")


def test_missing_test_database_url_is_rejected_in_test_mode() -> None:
    from app.db.migration_config import resolve_database_url

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL"):
        resolve_database_url(migration_settings(test_database_url=""), mode="test")


def test_test_mode_never_falls_back_to_database_url() -> None:
    from app.db.migration_config import resolve_database_url

    settings = migration_settings(test_database_url="", database_url="postgresql://dev")

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL"):
        resolve_database_url(settings, mode="test")


@pytest.mark.parametrize(
    ("url", "message"),
    [
        (
            "postgresql+asyncpg://sph_market_test_user:secret@localhost/other_db",
            "database",
        ),
        (
            "postgresql+asyncpg://other_user:secret@localhost/sph_market_test",
            "username",
        ),
    ],
)
def test_test_mode_rejects_incorrect_database_identity(url: str, message: str) -> None:
    from app.db.migration_config import resolve_database_url

    with pytest.raises(RuntimeError, match=message):
        resolve_database_url(migration_settings(test_database_url=url), mode="test")


def test_unsupported_migration_mode_is_rejected() -> None:
    from app.db.migration_config import resolve_database_url

    with pytest.raises(ValueError, match="mode"):
        resolve_database_url(migration_settings(), mode="production")


@pytest.mark.parametrize(
    ("database", "user"),
    [("sph_market_test", "sph_market_test_user")],
)
def test_connected_test_database_identity_is_accepted(database: str, user: str) -> None:
    from app.db.migration_config import validate_test_database_identity

    validate_test_database_identity(database, user)


@pytest.mark.parametrize(
    ("database", "user", "message"),
    [
        ("sph_market_dev", "sph_market_test_user", "database"),
        ("sph_market_test", "sph_market_dev_user", "username"),
    ],
)
def test_connected_test_database_identity_is_rejected(
    database: str, user: str, message: str
) -> None:
    from app.db.migration_config import validate_test_database_identity

    with pytest.raises(RuntimeError, match=message):
        validate_test_database_identity(database, user)
