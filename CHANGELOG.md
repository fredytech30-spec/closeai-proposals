# Changelog

All notable changes to this project are documented in this file (Keep a Changelog format).

## [Unreleased]
- **Backend (Signed Public Portal Tokens)**: Added `backend/proposals/tokens.py` (`make_public_token`, `verify_public_token`, `get_public_token_max_age`) using salted Django `TimestampSigner` with configurable TTL (`PUBLIC_PORTAL_TOKEN_MAX_AGE`) and typed `InvalidTokenError`/`ExpiredTokenError` (`401`) & `ValidationError` (`400`) guards, plus 5 automated unit tests in `backend/proposals/tests.py` (16 total passing Django tests).
- **Backend (Exception Hierarchy & HTTP JSON Mapping)**: Added `backend/proposals/exceptions.py` (`CloseAIError` hierarchy for `400`/`401`/`403`/`404`/`409`, `map_exception`, `exception_to_json_response`, and `@api_error_handler`) and refactored `backend/proposals/views.py` to return structured JSON error envelopes (`error`, `code`, `status`, `details`) with strict input validation and `409 Conflict` state-transition guards, verified by 11 passing Django tests.
- **Backend (Models & Audit Trail)**: Upgraded `Proposal` with `TextChoices`, audit/e-signature/optimistic-locking fields (`sent_at`, `signed_ip`, `signature_image`, `signature_hash`, `view_count`, `last_viewed_at`, `version`, `updated_at`), DB `CheckConstraint`s, indexes, and client-safe `to_public_dict()`; added append-only immutable `ProposalEvent` model, migration `0002`, and automated tests.
- Added Principal-grade ARCHITECTURE.md and 20+ task ROADMAP.md for autonomous 6x/day continuous delivery.
