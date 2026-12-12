"""Business-level errors mapped to HTTP status codes by the router."""

from __future__ import annotations


class BusinessError(RuntimeError):
    """Base class: ``code`` is stable for the UI, ``status`` is the HTTP status."""

    status = 400
    code = "business_error"

    def __init__(self, message: str, *, code: str | None = None, status: int | None = None) -> None:
        super().__init__(message)
        if code:
            self.code = code
        if status:
            self.status = status


class NotFoundError(BusinessError):
    status = 404
    code = "not_found"


class ConflictError(BusinessError):
    status = 409
    code = "conflict"


class ValidationError(BusinessError):
    status = 422
    code = "validation_error"


class EngineError(BusinessError):
    status = 503
    code = "engine_error"
