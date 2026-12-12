from app.core.config import Settings
from app.main import create_app


def test_application_metadata():
    config = Settings(
        app_name="Test Application",
        app_version="1.0.0",
        _env_file=None,
    )

    app = create_app(config)

    assert app.title == "Test Application"
    assert app.version == "1.0.0"


def test_development_documentation():
    config = Settings(
        app_env="development",
        _env_file=None,
    )

    app = create_app(config)

    assert app.docs_url == "/docs"
    assert app.openapi_url == "/openapi.json"


def test_production_documentation_disabled():
    config = Settings(
        app_env="production",
        _env_file=None,
    )

    app = create_app(config)

    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None


def test_application_instances_are_independent():
    assert create_app() is not create_app()