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
from app.core.logging import unexpected_context
from app.core.responses import error_response, unexpected_error_response

logger = logging.getLogger(__name__)


# Only reviewed public messages may cross the HTTP exception boundary.
PUBLIC_ERRORS = {
    "Provider rate is stale. Use a manual rate or wait for the next daily update.": None,
    "Provider request limit reached. Retry after 20 minutes.": None,
    "No approved provider configured for this pair": None,
    "Refresh failed or rate changed. Check provider and reload the currency.": None,
    "Switch to automatic mode explicitly": None,
    "Configure the currency first": None,
    "In-stock offers cannot include a separate shipping fee.": "shipping_fee",
    "Selling price is outside the supported range": None,
    "Invalid shipping fee": "shipping_fee",
    "Fixed selling price must be positive": "selling_price",
    "Supplier price is required for dynamic pricing": "supplier_price",
    "No active exchange rate": "supplier_currency",
    "Automatic exchange rate is stale": "supplier_currency",
    "Invalid dynamic pricing inputs": "supplier_currency",
    "Stock cannot be negative": "quantity_change",
    "Idempotency key reused with different adjustment": None,
    "Invalid cumulative receipt": "received_quantity",
    "Incoming stock is unavailable": None,
    "Final receipt cannot be changed": None,
    "No pending price or reason": None,
    "Fresh validated automatic rate required": None,
    "Currency not configured": None,
    "Invalid exchange rate": "rate",
    "Campaign cannot be cancelled": None,
    "Estimated arrival must follow closing": "estimated_arrival_at",
    "Select an eligible procurement batch.": "batch_id",
    "This batch has already closed.": "batch_id",
    "Select an eligible campaign for this batch.": "moq_campaign_id",
    "Image must be between 1 byte and 5 MiB": "file",
    "Upload a JPEG, PNG, or WebP image matching its content type": "file",
    "Image type or dimensions are invalid": "file",
    "Image data is invalid": "file",
    "Product image storage is unavailable": None,
    "Image upload failed": None,
    "Offer is not eligible for activation": None,
    "Pending proposal changed": None,
    "Pricing inputs changed; recalculate proposal": None,
    "Batch cannot be opened": None,
    "Batch cannot be cancelled": None,
    "Pending payments must be reconciled before batch closure": None,
}
STATUS_MESSAGES = {
    400: "Check your request and try again.",
    401: "Your session could not be restored. Please sign in again.",
    403: "You do not have permission to perform this action.",
    404: "The requested record could not be found.",
    409: "This record conflicts with its current state. Refresh and try again.",
    413: "The uploaded file is too large.",
    422: "Please check the information you entered.",
    429: "Too many requests. Please wait and try again.",
    503: "The service is temporarily unavailable. Please try again.",
}


def validation_detail(error):
    loc = tuple(
        part
        for part in error.get("loc", ())
        if part not in ("OfferCreate", "list[OfferCreate]")
    )
    kind = error.get("type", "")
    message = {
        "missing": "This field is required.",
        "greater_than": "Enter a value greater than the minimum.",
        "greater_than_equal": "Enter a value at least equal to the minimum.",
        "decimal_parsing": "Enter a valid decimal amount.",
        "decimal_max_places": "Use at most two decimal places.",
        "string_too_long": "Shorten this value.",
        "string_too_short": "Enter a longer value.",
        "uuid_parsing": "Select a valid record.",
        "string_pattern_mismatch": "Check the format of this value.",
    }.get(kind, "Enter a valid value.")
    if kind == "greater_than" and loc and loc[-1] == "selling_price":
        message = "Enter a selling price greater than zero."
    if loc and loc[-1] == "shipping_fee" and kind == "greater_than_equal":
        message = "Enter a shipping fee of zero or more."
    return {"loc": loc, "type": kind, "message": message}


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
        details = [validation_detail(error) for error in exc.errors()]
        return error_response(
            request,
            "VALIDATION_ERROR",
            "Please correct the highlighted fields.",
            details,
            422,
        )

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        message = STATUS_MESSAGES.get(
            exc.status_code, "The request could not be completed."
        )
        field = None
        if isinstance(exc.detail, str) and exc.detail in PUBLIC_ERRORS:
            message = exc.detail
            field = PUBLIC_ERRORS[message]
        if exc.status_code == 401 and request.url.path.endswith("/auth/login"):
            message = "Invalid username or password."
        return error_response(
            request,
            "VALIDATION_ERROR" if field else "HTTP_ERROR",
            message,
            {field: message} if field else None,
            exc.status_code,
            exc.headers,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception):
        logger.error(
            "unexpected application error",
            extra=unexpected_context(request.state.request_id, exc),
        )
        return unexpected_error_response(request)
