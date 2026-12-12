import pytest

from app.core.config import Settings
from tests.conftest import get_test_database_url


def test_missing_test_database_url_is_rejected() -> None:
    config = Settings(test_database_url="", _env_file=None)

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is required"):
        get_test_database_url(config)


def test_development_database_url_is_never_used_as_fallback() -> None:
    config = Settings(
        database_url="postgresql+asyncpg://dev:secret@localhost/smh_market",
        test_database_url="",
        _env_file=None,
    )

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is required"):
        get_test_database_url(config)


@pytest.mark.parametrize(
    "url, message",
    [
        (
            "postgresql+asyncpg://smh_market_test_user:secret@localhost/smh_market",
            "smh_market_test database",
        ),
        (
            "postgresql+asyncpg://other_user:secret@localhost/smh_market_test",
            "smh_market_test_user role",
        ),
    ],
)
def test_unsafe_test_database_url_is_rejected(url: str, message: str) -> None:
    with pytest.raises(RuntimeError, match=message):
        get_test_database_url(Settings(test_database_url=url, _env_file=None))
