from collections.abc import Mapping

from fastapi.responses import JSONResponse
from starlette.requests import Request
from starlette.status import HTTP_500_INTERNAL_SERVER_ERROR


def error_response(
    request: Request,
    code: str,
    message: str,
    details: object,
    status_code: int,
    headers: Mapping[str, str] | None = None,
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


def unexpected_error_response(request: Request) -> JSONResponse:
    return error_response(
        request,
        "INTERNAL_SERVER_ERROR",
        "An internal server error occurred.",
        None,
        HTTP_500_INTERNAL_SERVER_ERROR,
    )
