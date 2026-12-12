from typing import Any


class ApplicationError(Exception):
    """Base class for business errors independent of HTTP."""

    code = "APPLICATION_ERROR"
    message = "The application could not complete the request."

    def __init__(self, message: str | None = None, details: Any = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details


class ResourceNotFoundError(ApplicationError):
    code = "RESOURCE_NOT_FOUND"
    message = "The requested resource was not found."


class ConflictError(ApplicationError):
    code = "CONFLICT"
    message = "The request conflicts with the current state."


class PermissionDeniedError(ApplicationError):
    code = "PERMISSION_DENIED"
    message = "You do not have permission to perform this action."


class ProviderUnavailableError(ApplicationError):
    code = "PROVIDER_UNAVAILABLE"
    message = "A required service is temporarily unavailable."
