from fastapi import FastAPI

import app.db.models
from app.api import api_router
from app.core.config import Settings, settings
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import create_engine, create_session_factory
from app.health import health_router
from app.lifespan import DisposableEngine, make_lifespan
from app.modules.notifications.provider import MockNotificationProvider
from app.modules.payments.provider import MockPaymentProvider


def create_app(
    config: Settings = settings,
    database_engine: DisposableEngine | None = None,
) -> FastAPI:
    configure_logging()
    app = FastAPI(
        title=config.app_name,
        version=config.app_version,
        debug=config.debug and config.app_env != "production",
        lifespan=make_lifespan(create_engine, create_session_factory),
        docs_url="/docs" if config.app_env != "production" else None,
        redoc_url="/redoc" if config.app_env != "production" else None,
        openapi_url="/openapi.json" if config.app_env != "production" else None,
    )

    app.state.settings = config
    app.state.db_engine = database_engine
    app.state.injected_engine = database_engine
    app.state.payment_provider = MockPaymentProvider() if config.payment_provider == "mock" and config.app_env != "production" else None
    app.state.notification_provider = MockNotificationProvider() if config.notification_provider == "mock" and config.app_env != "production" else None
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    app.include_router(health_router)

    app.include_router(
        api_router,
        prefix=config.api_v1_prefix,
    )

    return app


app = create_app()
