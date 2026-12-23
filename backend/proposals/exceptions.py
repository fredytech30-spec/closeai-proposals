from functools import wraps
from typing import Any, Callable

from django.core.exceptions import (
    ObjectDoesNotExist,
    PermissionDenied as DjangoPermissionDenied,
    ValidationError as DjangoValidationError,
)
from django.db import IntegrityError
from django.http import Http404, JsonResponse


class CloseAIError(Exception):
    """Base domain exception mapped to structured JSON HTTP responses."""

    status_code: int = 500
    code: str = "internal_error"
    default_message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": self.message,
            "code": self.code,
            "status": self.status_code,
        }
        if self.details:
            payload["details"] = self.details
        return payload


# ---------------------------------------------------------------------------
# 400 Bad Request
# ---------------------------------------------------------------------------


class ValidationError(CloseAIError):
    status_code = 400
    code = "validation_error"
    default_message = "The request contains invalid input."


class MalformedPayloadError(ValidationError):
    code = "malformed_payload"
    default_message = "Malformed or unsupported JSON request body."


class MissingFieldError(ValidationError):
    code = "missing_field"
    default_message = "A required field is missing."


# ---------------------------------------------------------------------------
# 401 Unauthorized
# ---------------------------------------------------------------------------


class AuthenticationError(CloseAIError):
    status_code = 401
    code = "authentication_required"
    default_message = "Authentication credentials are missing or invalid."


class InvalidTokenError(AuthenticationError):
    code = "invalid_token"
    default_message = "The provided access token is invalid."


class ExpiredTokenError(AuthenticationError):
    code = "expired_token"
    default_message = "The provided access token has expired."


# ---------------------------------------------------------------------------
# 403 Forbidden
# ---------------------------------------------------------------------------


class PermissionDeniedError(CloseAIError):
    status_code = 403
    code = "permission_denied"
    default_message = "You do not have permission to perform this action."


# ---------------------------------------------------------------------------
# 404 Not Found
# ---------------------------------------------------------------------------


class NotFoundError(CloseAIError):
    status_code = 404
    code = "not_found"
    default_message = "The requested resource was not found."


class ProposalNotFoundError(NotFoundError):
    code = "proposal_not_found"
    default_message = "Proposal not found."


# ---------------------------------------------------------------------------
# 409 Conflict
# ---------------------------------------------------------------------------


class ConflictError(CloseAIError):
    status_code = 409
    code = "conflict"
    default_message = "The request conflicts with the current resource state."


class InvalidStateTransitionError(ConflictError):
    code = "invalid_state_transition"
    default_message = "This action is not allowed in the proposal's current status."


class VersionConflictError(ConflictError):
    code = "version_conflict"
    default_message = "The proposal was modified concurrently. Please refresh and retry."


class ProposalLockedError(ConflictError):
    code = "proposal_locked"
    default_message = "Signed or paid proposals are locked and cannot be modified."


def map_exception(exc: Exception) -> CloseAIError:
    """Normalize domain and framework exceptions into a CloseAIError instance."""
    if isinstance(exc, CloseAIError):
        return exc
    if isinstance(exc, (Http404, ObjectDoesNotExist)):
        return NotFoundError(str(exc) or None)
    if isinstance(exc, DjangoPermissionDenied):
        return PermissionDeniedError(str(exc) or None)
    if isinstance(exc, DjangoValidationError):
        details = {"messages": exc.messages} if hasattr(exc, "messages") else None
        return ValidationError(
            "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc),
            details=details,
        )
    if isinstance(exc, IntegrityError):
        return ConflictError("Request conflicts with database integrity constraints.")
    return CloseAIError()


def exception_to_json_response(exc: Exception) -> JsonResponse:
    """Convert any supported domain or Django exception into a JSON HTTP response."""
    domain_exc = map_exception(exc)
    return JsonResponse(domain_exc.to_dict(), status=domain_exc.status_code)


def api_error_handler(view_func: Callable[..., JsonResponse]) -> Callable[..., JsonResponse]:
    """Decorator that maps domain and Django exceptions to structured JSON responses."""

    @wraps(view_func)
    def _wrapped(*args: Any, **kwargs: Any) -> JsonResponse:
        try:
            return view_func(*args, **kwargs)
        except (
            CloseAIError,
            Http404,
            ObjectDoesNotExist,
            DjangoPermissionDenied,
            DjangoValidationError,
            IntegrityError,
        ) as exc:
            return exception_to_json_response(exc)

    return _wrapped
