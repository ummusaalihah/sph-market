from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import api_router
from app.core.config import Settings, settings
from app.db.session import engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        await engine.dispose()


def create_app(config: Settings = settings) -> FastAPI:
    app = FastAPI(
        title=config.app_name,
        version=config.app_version,
        debug=config.debug,
        lifespan=lifespan,
        docs_url="/docs" if config.app_env != "production" else None,
        redoc_url="/redoc" if config.app_env != "production" else None,
        openapi_url="/openapi.json" if config.app_env != "production" else None,
    )

    app.state.settings = config

    app.include_router(
        api_router,
        prefix=config.api_v1_prefix,
    )

    return app


app = create_app()