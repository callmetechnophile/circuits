"""Domain exception hierarchy for ECB."""

from __future__ import annotations


class DomainError(Exception):
    """Base error for all ECB domain and policy violations."""

    code: str = "DOMAIN_ERROR"
    http_status: int = 400

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code
        self.message = message


class NotFoundError(DomainError):
    code = "NOT_FOUND"
    http_status = 404


class AuthorizationError(DomainError):
    code = "FORBIDDEN"
    http_status = 403


class AuthenticationError(DomainError):
    code = "UNAUTHORIZED"
    http_status = 401


class ConflictError(DomainError):
    code = "CONFLICT"
    http_status = 409


class ImmutableRecordError(DomainError):
    code = "IMMUTABLE_RECORD"
    http_status = 409


class InvalidTransitionError(DomainError):
    code = "INVALID_TRANSITION"
    http_status = 422


class PolicyDeniedError(DomainError):
    code = "POLICY_DENIED"
    http_status = 403


class ValidationDomainError(DomainError):
    code = "VALIDATION_ERROR"
    http_status = 422


class RateLimitError(DomainError):
    code = "RATE_LIMITED"
    http_status = 429
