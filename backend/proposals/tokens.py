from datetime import timedelta
import uuid

from django.conf import settings
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

from proposals.exceptions import ExpiredTokenError, InvalidTokenError, ValidationError

PUBLIC_PORTAL_SALT = "closeai.proposals.public-portal.v1"
DEFAULT_PUBLIC_TOKEN_MAX_AGE = 30 * 24 * 60 * 60  # 30 days in seconds


def _get_signer() -> TimestampSigner:
    return TimestampSigner(salt=PUBLIC_PORTAL_SALT)


def _normalize_proposal_uuid(proposal_id: uuid.UUID | str) -> uuid.UUID:
    if isinstance(proposal_id, uuid.UUID):
        return proposal_id
    if isinstance(proposal_id, str):
        stripped = proposal_id.strip()
        if stripped:
            try:
                return uuid.UUID(stripped)
            except ValueError as exc:
                raise ValidationError(
                    "proposal_id must be a valid UUID.",
                    details={"field": "proposal_id"},
                ) from exc
    raise ValidationError(
        "proposal_id must be a valid UUID.",
        details={"field": "proposal_id"},
    )


def get_public_token_max_age() -> int:
    """Return configured public portal token TTL in seconds."""
    raw = getattr(settings, "PUBLIC_PORTAL_TOKEN_MAX_AGE", DEFAULT_PUBLIC_TOKEN_MAX_AGE)
    try:
        ttl = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_PUBLIC_TOKEN_MAX_AGE
    return max(1, ttl)


def make_public_token(proposal_id: uuid.UUID | str) -> str:
    """Create a cryptographically signed, timestamped token for a proposal UUID."""
    normalized_uuid = _normalize_proposal_uuid(proposal_id)
    return _get_signer().sign(str(normalized_uuid))


def verify_public_token(
    token: str,
    *,
    max_age: int | timedelta | None = None,
) -> uuid.UUID:
    """Verify a signed public portal token and return the embedded proposal UUID.

    Raises:
        InvalidTokenError: If the token is missing, malformed, or tampered with.
        ExpiredTokenError: If the token age exceeds ``max_age``.
    """
    if not isinstance(token, str) or not token.strip():
        raise InvalidTokenError("Public portal token is required.")

    effective_max_age = get_public_token_max_age() if max_age is None else max_age

    try:
        unsigned_value = _get_signer().unsign(token.strip(), max_age=effective_max_age)
    except SignatureExpired as exc:
        raise ExpiredTokenError("Public portal token has expired.") from exc
    except BadSignature as exc:
        raise InvalidTokenError("Public portal token is invalid or tampered.") from exc

    try:
        return uuid.UUID(unsigned_value)
    except ValueError as exc:
        raise InvalidTokenError("Public portal token payload is invalid.") from exc
