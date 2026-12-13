import logging

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.core.exceptions import (
    ApplicationError,
    ConflictError,
    PermissionDeniedError,
    ProviderUnavailableError,
    ResourceNotFoundError,
)
from app.core.responses import error_response, unexpected_error_response

logger = logging.getLogger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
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
        return unexpected_error_response(request)
