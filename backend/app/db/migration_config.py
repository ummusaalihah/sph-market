from sqlalchemy import make_url

from app.core.config import Settings

EXPECTED_TEST_DATABASE = "sph_market_test"
EXPECTED_TEST_USER = "sph_market_test_user"
SUPPORTED_MIGRATION_MODES = frozenset({"normal", "test"})


def validate_test_database_identity(database: str, user: str) -> None:
    if database != EXPECTED_TEST_DATABASE:
        raise RuntimeError(
            "Test migrations require the sph_market_test database."
        )
    if user != EXPECTED_TEST_USER:
        raise RuntimeError(
            "Test migrations require the sph_market_test_user username."
        )


def resolve_database_url(settings: Settings, mode: str) -> str:
    if mode not in SUPPORTED_MIGRATION_MODES:
        raise ValueError(f"Unsupported migration mode: {mode}")

    if mode == "normal":
        if not settings.database_url:
            raise RuntimeError("DATABASE_URL is required for normal migrations.")
        return settings.database_url

    if not settings.test_database_url:
        raise RuntimeError("TEST_DATABASE_URL is required for test migrations.")

    try:
        url = make_url(settings.test_database_url)
    except Exception as error:
        raise RuntimeError("TEST_DATABASE_URL is invalid.") from error

    validate_test_database_identity(url.database, url.username)
    return settings.test_database_url
