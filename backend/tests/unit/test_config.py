import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_debug_string_conversion():
    # Arrange
    settings = Settings(debug="false", _env_file=None)

    # Act
    result = settings.debug

    # Assert
    assert result is False

def test_invalid_app_environment():
    with pytest.raises(ValidationError):
        Settings(app_env="banana", _env_file=None)


def test_invalid_debug_value():
    with pytest.raises(ValidationError):
        Settings(debug="invalid", _env_file=None)

@pytest.mark.parametrize(
    "environment",
    ["development", "testing", "production"]
)
def test_valid_app_environment(environment):
    settings = Settings(
        app_env=environment,
        _env_file=None
    )

    assert settings.app_env == environment

def test_environment_variable_override(monkeypatch):
    monkeypatch.setenv("DEBUG", "true")

    settings = Settings(_env_file=None)

    assert settings.debug is True

def test_default_settings(monkeypatch):
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)
        monkeypatch.delenv(field.lower(), raising=False)

    settings = Settings(_env_file=None)

    assert settings.app_name == "SPH Market"
    assert settings.app_version == "0.1.0"
    assert settings.app_env == "development"
    assert settings.debug is False
    assert settings.api_v1_prefix == "/api/v1"

def test_environment_precedence(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("DEBUG=false\n")

    monkeypatch.setenv("DEBUG", "true")

    settings = Settings(_env_file=env_file)

    assert settings.debug is True

def test_empty_optional_environment_value_uses_default(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("REFRESH_COOKIE_SECURE=\n")

    settings = Settings(_env_file=env_file)

    assert settings.refresh_cookie_secure is None