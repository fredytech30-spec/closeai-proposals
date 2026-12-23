# Changelog

All notable changes to this project are documented in this file (Keep a Changelog format).

## [Unreleased]
- **Backend (Exception Hierarchy & HTTP JSON Mapping)**: Added `backend/proposals/exceptions.py` (`CloseAIError` hierarchy for `400`/`401`/`403`/`404`/`409`, `map_exception`, `exception_to_json_response`, and `@api_error_handler`) and refactored `backend/proposals/views.py` to return structured JSON error envelopes (`error`, `code`, `status`, `details`) with strict input validation and `409 Conflict` state-transition guards, verified by 11 passing Django tests.
- **Backend (Models & Audit Trail)**: Upgraded `Proposal` with `TextChoices`, audit/e-signature/optimistic-locking fields (`sent_at`, `signed_ip`, `signature_image`, `signature_hash`, `view_count`, `last_viewed_at`, `version`, `updated_at`), DB `CheckConstraint`s, indexes, and client-safe `to_public_dict()`; added append-only immutable `ProposalEvent` model, migration `0002`, and automated tests.
- Added Principal-grade ARCHITECTURE.md and 20+ task ROADMAP.md for autonomous 6x/day continuous delivery.
