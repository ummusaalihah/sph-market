import logging
import time
from contextlib import asynccontextmanager
from typing import Protocol
from uuid import uuid4

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.status import HTTP_500_INTERNAL_SERVER_ERROR

from app.api import api_router
from app.core.config import Settings, settings
from app.core.exceptions import (
    ApplicationError,
    ConflictError,
    PermissionDeniedError,
    ProviderUnavailableError,
    ResourceNotFoundError,
)
from app.core.logging import configure_logging
from app.db.session import create_engine, create_session_factory
from app.health import health_router

logger = logging.getLogger(__name__)


class DisposableEngine(Protocol):
    async def dispose(self) -> None: ...


def error_response(
    request: Request,
    code: str,
    message: str,
    details: object,
    status_code: int,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details,
                "request_id": request_id,
            }
        },
        headers={**(headers or {}), "X-Request-ID": request_id},
    )


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = f"req_{uuid4().hex}"
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - final HTTP boundary must return a safe 500
            logger.error(
                "unexpected application error", extra={"request_id": request_id}
            )
            response = error_response(
                request,
                "INTERNAL_SERVER_ERROR",
                "An internal server error occurred.",
                None,
                500,
            )
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request completed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    if app.state.db_engine is None:
        app.state.db_engine = create_engine(app.state.settings)
    if app.state.injected_engine is None:
        app.state.session_factory = create_session_factory(app.state.db_engine)
    try:
        yield
    finally:
        await app.state.db_engine.dispose()
        app.state.db_engine = None
        app.state.session_factory = None


def create_app(
    config: Settings = settings,
    database_engine: DisposableEngine | None = None,
) -> FastAPI:
    configure_logging()
    app = FastAPI(
        title=config.app_name,
        version=config.app_version,
        debug=config.debug and config.app_env != "production",
        lifespan=lifespan,
        docs_url="/docs" if config.app_env != "production" else None,
        redoc_url="/redoc" if config.app_env != "production" else None,
        openapi_url="/openapi.json" if config.app_env != "production" else None,
    )

    app.state.settings = config
    app.state.db_engine = database_engine
    app.state.injected_engine = database_engine
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(ApplicationError)
    async def application_error_handler(request: Request, exc: ApplicationError):
        status_code = next(
            (
                status
                for kind, status in (
                    (ResourceNotFoundError, 404),
                    (ConflictError, 409),
                    (PermissionDeniedError, 403),
                    (ProviderUnavailableError, 503),
                )
                if isinstance(exc, kind)
            ),
            400,
        )
        if status_code >= 500:
            logger.error(
                "application error",
                extra={"request_id": request.state.request_id, "error_code": exc.code},
            )
        return error_response(request, exc.code, exc.message, exc.details, status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        details = [
            {"loc": error.get("loc"), "type": error.get("type")}
            for error in exc.errors()
        ]
        return error_response(
            request, "VALIDATION_ERROR", "Request validation failed.", details, 422
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        return error_response(
            request,
            "HTTP_ERROR",
            "The request could not be completed.",
            None,
            exc.status_code,
            exc.headers,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception):
        logger.error(
            "unexpected application error",
            extra={"request_id": request.state.request_id},
        )
        return error_response(
            request,
            "INTERNAL_SERVER_ERROR",
            "An internal server error occurred.",
            None,
            HTTP_500_INTERNAL_SERVER_ERROR,
        )

    app.include_router(health_router)

    app.include_router(
        api_router,
        prefix=config.api_v1_prefix,
    )

    return app


app = create_app()
