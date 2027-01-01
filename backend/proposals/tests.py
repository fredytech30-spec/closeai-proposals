import importlib.util
from decimal import Decimal
import json
import logging
import os
from pathlib import Path
import re
from unittest import mock
import uuid

from django.conf import settings
from django.core.cache import caches
from django.core.exceptions import (
    PermissionDenied as DjangoPermissionDenied,
    ValidationError as DjangoValidationError,
)
from django.core.signing import TimestampSigner
from django.db import IntegrityError, OperationalError, transaction
from django.http import Http404, HttpRequest, JsonResponse
from django.test import RequestFactory, TestCase, override_settings

from proposals.exceptions import (
    AuthenticationError,
    CloseAIError,
    ConflictError,
    ExpiredTokenError,
    InvalidStateTransitionError,
    InvalidTokenError,
    MalformedPayloadError,
    MissingFieldError,
    NotFoundError,
    PermissionDeniedError,
    ProposalLockedError,
    ProposalNotFoundError,
    ValidationError,
    VersionConflictError,
    api_error_handler,
    exception_to_json_response,
)
from proposals.engine import generate_reference
from proposals.models import LineItem, Milestone, Proposal, ProposalEvent
from proposals.services import duplicate_proposal, generate_proposal
from proposals.tokens import (
    PUBLIC_PORTAL_SALT,
    make_public_token,
    verify_public_token,
)


class CloseAIProposalAPITests(TestCase):
    def _post_json(self, url: str, data: dict):
        return self.client.post(
            url,
            data=json.dumps(data),
            content_type="application/json",
        )

    def test_generate_proposal_from_call_notes(self) -> None:
        """Generating a proposal from raw call notes creates persisted items & 30/40/30 milestones."""
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
            response = self._post_json(
                "/api/proposals/generate/",
                {
                    "notes": (
                        "Discovery call with Elena Rossi at Lumina Biotech. "
                        "Target budget 15,000 EUR. Needs AI document copilot, "
                        "executive analytics dashboard, and CRM webhook integration."
                    ),
                    "client_name": "Elena Rossi",
                    "client_company": "Lumina Biotech",
                    "client_email": "elena@luminabiotech.eu",
                    "currency": "EUR",
                    "lang": "en",
                },
            )

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["status"], Proposal.STATUS_DRAFT)
        self.assertEqual(body["currency"], "EUR")
        self.assertEqual(body["client_name"], "Elena Rossi")
        self.assertEqual(body["subtotal"], 15000.0)
        self.assertEqual(len(body["line_items"]), 4)
        self.assertEqual(len(body["milestones"]), 3)
        self.assertEqual([m["percentage"] for m in body["milestones"]], [30, 40, 30])
        self.assertTrue(body["reference"].startswith("CL-"))
        self.assertEqual(Proposal.objects.count(), 1)

    def test_proposal_financial_math_subtotal_tax_and_deposit(self) -> None:
        """Subtotal, tax, grand total, and 30% deposit math are computed with exact precision."""
        proposal = Proposal.objects.create(
            reference="CL-2026-901",
            title="Precision Billing Audit",
            client_name="Claire Moreau",
            client_company="Atelier Nord",
            currency=Proposal.CURRENCY_EUR,
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Architecture Sprint",
            quantity=Decimal("2.00"),
            unit_price=Decimal("1500.00"),
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Deployment & QA",
            quantity=Decimal("1.00"),
            unit_price=Decimal("2000.00"),
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Kickoff deposit",
            due_offset="Upon signature",
            percentage=30,
        )

        response = self.client.get(f"/api/proposals/{proposal.id}/")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["subtotal"], 5000.0)
        self.assertEqual(data["tax"], 1000.0)
        self.assertEqual(data["total"], 6000.0)
        self.assertEqual(data["deposit_amount"], 1800.0)
        self.assertEqual(data["milestones"][0]["amount"], 1800.0)

    def test_full_lifecycle_draft_sent_signed_deposit_paid(self) -> None:
        """A proposal cleanly transitions through DRAFT -> SENT -> SIGNED -> DEPOSIT_PAID."""
        proposal = Proposal.objects.create(
            reference="CL-2026-902",
            title="Full Lifecycle Engagement",
            client_name="David Kim",
            client_company="Kestrel Labs",
            currency=Proposal.CURRENCY_USD,
            tax_rate=Decimal("0.00"),
            deposit_percent=30,
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Core Platform Build",
            quantity=Decimal("1.00"),
            unit_price=Decimal("10000.00"),
        )

        # DRAFT -> SENT
        res_send = self._post_json(f"/api/proposals/{proposal.id}/send/", {})
        self.assertEqual(res_send.status_code, 200)
        self.assertEqual(res_send.json()["status"], Proposal.STATUS_SENT)

        # SENT -> SIGNED
        res_sign = self._post_json(
            f"/api/proposals/{proposal.id}/sign/",
            {"signerName": "David Kim"},
        )
        self.assertEqual(res_sign.status_code, 200)
        signed_data = res_sign.json()
        self.assertEqual(signed_data["status"], Proposal.STATUS_SIGNED)
        self.assertEqual(signed_data["signed_by_name"], "David Kim")
        self.assertIsNotNone(signed_data["signed_at"])

        # SIGNED -> DEPOSIT_PAID
        res_pay = self._post_json(f"/api/proposals/{proposal.id}/pay-deposit/", {})
        self.assertEqual(res_pay.status_code, 200)
        paid_data = res_pay.json()
        self.assertEqual(paid_data["status"], Proposal.STATUS_DEPOSIT_PAID)
        self.assertIsNotNone(paid_data["deposit_paid_at"])
        self.assertEqual(paid_data["deposit_amount"], 3000.0)

    def test_invalid_transition_guard_cannot_pay_deposit_before_signing(self) -> None:
        """Deposit payment is rejected unless the proposal is already SIGNED."""
        proposal = Proposal.objects.create(
            reference="CL-2026-903",
            title="Guardrail Verification",
            client_name="Nadia Benali",
            currency=Proposal.CURRENCY_EUR,
        )

        # Reject pay-deposit in DRAFT (409 Conflict)
        res_draft = self._post_json(f"/api/proposals/{proposal.id}/pay-deposit/", {})
        self.assertEqual(res_draft.status_code, 409)
        self.assertEqual(res_draft.json()["code"], "invalid_state_transition")
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, Proposal.STATUS_DRAFT)

        # Move to SENT and still reject pay-deposit (409 Conflict)
        self._post_json(f"/api/proposals/{proposal.id}/send/", {})
        res_sent = self._post_json(f"/api/proposals/{proposal.id}/pay-deposit/", {})
        self.assertEqual(res_sent.status_code, 409)
        self.assertEqual(res_sent.json()["code"], "invalid_state_transition")

        # Reject sign without signerName (400 Bad Request)
        res_bad_sign = self._post_json(f"/api/proposals/{proposal.id}/sign/", {"signerName": "   "})
        self.assertEqual(res_bad_sign.status_code, 400)
        self.assertEqual(res_bad_sign.json()["code"], "missing_field")

        proposal.refresh_from_db()
        self.assertEqual(proposal.status, Proposal.STATUS_SENT)
        self.assertIsNone(proposal.deposit_paid_at)

    def test_openapi_schema_endpoint(self) -> None:
        """GET /api/schema/ returns a valid OpenAPI 3.1.0 JSON contract."""
        res = self.client.get("/api/schema/")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["openapi"], "3.1.0")
        self.assertIn("/api/proposals/generate/", payload["paths"])
        self.assertIn("/api/proposals/{id}/sign/", payload["paths"])

    def test_delete_proposal_cascades_line_items_and_milestones(self) -> None:
        """Deleting a proposal removes the proposal and all child records."""
        proposal = Proposal.objects.create(
            reference="CL-2026-904",
            title="Disposable Draft",
            client_name="Thomas Weber",
            currency=Proposal.CURRENCY_EUR,
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Discovery",
            quantity=Decimal("1.00"),
            unit_price=Decimal("1000.00"),
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Kickoff",
            due_offset="Day 1",
            percentage=30,
        )

        res_delete = self.client.delete(f"/api/proposals/{proposal.id}/")
        self.assertEqual(res_delete.status_code, 200)
        self.assertTrue(res_delete.json()["deleted"])

        self.assertEqual(Proposal.objects.filter(pk=proposal.id).count(), 0)
        self.assertEqual(LineItem.objects.count(), 0)
        self.assertEqual(Milestone.objects.count(), 0)

        res_get = self.client.get(f"/api/proposals/{proposal.id}/")
        self.assertEqual(res_get.status_code, 404)


class ProposalModelHardeningTests(TestCase):
    def test_text_choices_and_audit_fields_in_to_dict_and_to_public_dict(self) -> None:
        """Proposal exposes TextChoices, audit fields, and strips internal notes/IP in to_public_dict()."""
        proposal = Proposal.objects.create(
            reference="CL-2026-950",
            title="Enterprise Security Audit",
            client_name="Sonia Diallo",
            client_company="Aegis Cloud",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.DRAFT,
            source_notes="Internal discovery note: budget ceiling 25k EUR, sensitive margin.",
            signed_ip="203.0.113.42",
            signature_hash="a" * 64,
            signature_image="data:image/png;base64,iVBORw0KGgo=",
            view_count=3,
            version=2,
        )

        self.assertEqual(Proposal.CURRENCY_EUR, Proposal.Currency.EUR)
        self.assertEqual(Proposal.STATUS_DRAFT, Proposal.Status.DRAFT)

        full_dict = proposal.to_dict()
        self.assertEqual(full_dict["source_notes"], proposal.source_notes)
        self.assertEqual(full_dict["signed_ip"], "203.0.113.42")
        self.assertEqual(full_dict["signature_hash"], "a" * 64)
        self.assertEqual(full_dict["signature_image"], "data:image/png;base64,iVBORw0KGgo=")
        self.assertEqual(full_dict["view_count"], 3)
        self.assertEqual(full_dict["version"], 2)
        self.assertIsNotNone(full_dict["updated_at"])
        self.assertIsNotNone(full_dict["expires_at"])

        public_dict = proposal.to_public_dict()
        self.assertNotIn("source_notes", public_dict)
        self.assertNotIn("signed_ip", public_dict)
        self.assertEqual(public_dict["signature_hash"], "a" * 64)
        self.assertEqual(public_dict["version"], 2)
        self.assertEqual(public_dict["reference"], "CL-2026-950")

    def test_database_check_constraints_reject_invalid_values(self) -> None:
        """DB CheckConstraints reject out-of-range tax_rate, deposit_percent, validity_days, version, line items, and milestones."""
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Proposal.objects.create(
                    reference="CL-2026-951",
                    title="Invalid Tax",
                    client_name="Alice",
                    tax_rate=Decimal("120.00"),
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Proposal.objects.create(
                    reference="CL-2026-952",
                    title="Invalid Deposit",
                    client_name="Alice",
                    deposit_percent=105,
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Proposal.objects.create(
                    reference="CL-2026-953",
                    title="Invalid Validity",
                    client_name="Alice",
                    validity_days=0,
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Proposal.objects.create(
                    reference="CL-2026-954",
                    title="Invalid Version",
                    client_name="Alice",
                    version=0,
                )

        valid_proposal = Proposal.objects.create(
            reference="CL-2026-955",
            title="Valid Parent",
            client_name="Alice",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                LineItem.objects.create(
                    proposal=valid_proposal,
                    title="Negative Qty",
                    quantity=Decimal("-1.00"),
                    unit_price=Decimal("100.00"),
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                LineItem.objects.create(
                    proposal=valid_proposal,
                    title="Negative Price",
                    quantity=Decimal("1.00"),
                    unit_price=Decimal("-50.00"),
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Milestone.objects.create(
                    proposal=valid_proposal,
                    title="Over 100%",
                    percentage=150,
                )

    def test_proposal_event_is_append_only_and_cascades_on_proposal_delete(self) -> None:
        """ProposalEvent forbids in-place updates and direct deletes, while cascading on Proposal deletion."""
        proposal = Proposal.objects.create(
            reference="CL-2026-956",
            title="Audit Trail Deal",
            client_name="Marc Dupont",
        )
        event = ProposalEvent.objects.create(
            proposal=proposal,
            event_type=ProposalEvent.EventType.CREATED,
            actor="sales@closeai.io",
            ip_address="198.51.100.10",
            payload={"engine": "deterministic"},
        )

        serialized = event.to_dict()
        self.assertEqual(serialized["proposal_id"], str(proposal.id))
        self.assertEqual(serialized["event_type"], ProposalEvent.EventType.CREATED)
        self.assertEqual(serialized["actor"], "sales@closeai.io")
        self.assertEqual(serialized["payload"], {"engine": "deterministic"})

        # Updating an existing event must fail
        event.actor = "tampered@evil.com"
        with self.assertRaises(ValueError):
            event.save()

        # Bulk queryset update must also fail
        with self.assertRaises(ValueError):
            ProposalEvent.objects.filter(pk=event.pk).update(actor="tampered")

        # Direct deletion must fail
        with self.assertRaises(ValueError):
            event.delete()

        # Parent proposal deletion cascades cleanly
        proposal.delete()
        self.assertEqual(ProposalEvent.objects.filter(pk=event.pk).count(), 0)


class ExceptionMappingAndHierarchyTests(TestCase):
    def _post_raw(self, url: str, body: str):
        return self.client.post(url, data=body, content_type="application/json")

    def test_exception_hierarchy_status_codes_and_json_envelope(self) -> None:
        """All domain exceptions and mapped Django exceptions yield structured JSON for 400/401/403/404/409."""
        cases = [
            (ValidationError("bad input"), 400, "validation_error"),
            (MalformedPayloadError(), 400, "malformed_payload"),
            (MissingFieldError("notes missing", details={"field": "notes"}), 400, "missing_field"),
            (AuthenticationError(), 401, "authentication_required"),
            (InvalidTokenError(), 401, "invalid_token"),
            (ExpiredTokenError(), 401, "expired_token"),
            (PermissionDeniedError(), 403, "permission_denied"),
            (NotFoundError(), 404, "not_found"),
            (ProposalNotFoundError(), 404, "proposal_not_found"),
            (ConflictError(), 409, "conflict"),
            (InvalidStateTransitionError(), 409, "invalid_state_transition"),
            (VersionConflictError(), 409, "version_conflict"),
            (ProposalLockedError(), 409, "proposal_locked"),
            (DjangoValidationError(["Invalid tax rate"]), 400, "validation_error"),
            (DjangoPermissionDenied("Forbidden"), 403, "permission_denied"),
            (Http404("Missing item"), 404, "not_found"),
            (IntegrityError("UNIQUE constraint failed"), 409, "conflict"),
        ]

        factory = RequestFactory()
        for exc, expected_status, expected_code in cases:
            res = exception_to_json_response(exc)
            self.assertEqual(res.status_code, expected_status)
            body = json.loads(res.content)
            self.assertEqual(body["status"], expected_status)
            self.assertEqual(body["code"], expected_code)
            self.assertTrue(body["error"])

            @api_error_handler
            def _boom(_request: HttpRequest, _exc=exc) -> JsonResponse:
                raise _exc

            decorated_res = _boom(factory.get("/"))
            self.assertEqual(decorated_res.status_code, expected_status)
            self.assertEqual(json.loads(decorated_res.content)["code"], expected_code)

        self.assertTrue(issubclass(InvalidTokenError, CloseAIError))
        self.assertTrue(issubclass(ProposalLockedError, ConflictError))

    def test_views_return_structured_json_for_400_404_and_409(self) -> None:
        """Endpoints return structured JSON error payloads for malformed, missing, not-found, and conflict requests."""
        missing_id = uuid.uuid4()
        res_404 = self.client.get(f"/api/proposals/{missing_id}/")
        self.assertEqual(res_404.status_code, 404)
        self.assertEqual(res_404["Content-Type"], "application/json")
        body_404 = res_404.json()
        self.assertEqual(body_404["code"], "proposal_not_found")
        self.assertEqual(body_404["status"], 404)
        self.assertEqual(body_404["details"]["proposal_id"], str(missing_id))

        # 400 malformed JSON & non-object JSON
        res_bad_json = self._post_raw("/api/proposals/generate/", "{broken json")
        self.assertEqual(res_bad_json.status_code, 400)
        self.assertEqual(res_bad_json.json()["code"], "malformed_payload")

        res_list_json = self._post_raw("/api/proposals/generate/", '["not", "an", "object"]')
        self.assertEqual(res_list_json.status_code, 400)
        self.assertEqual(res_list_json.json()["code"], "malformed_payload")

        # 400 validation errors on numeric bounds & non-string field
        res_bad_tax = self._post_raw(
            "/api/proposals/generate/",
            json.dumps(
                {
                    "notes": "Build an API portal",
                    "client_name": "Alice",
                    "tax_rate": "150",
                }
            ),
        )
        self.assertEqual(res_bad_tax.status_code, 400)
        self.assertEqual(res_bad_tax.json()["code"], "validation_error")

        res_bad_type = self._post_raw(
            "/api/proposals/generate/",
            json.dumps({"notes": "Valid notes", "client_name": ["Alice"]}),
        )
        self.assertEqual(res_bad_type.status_code, 400)
        self.assertEqual(res_bad_type.json()["code"], "validation_error")

        # 409 conflict when signing or re-sending an already signed proposal
        proposal = Proposal.objects.create(
            reference="CL-2026-960",
            title="Conflict Guardrails",
            client_name="Lucas Martin",
            status=Proposal.Status.SIGNED,
        )
        res_resend = self._post_raw(f"/api/proposals/{proposal.id}/send/", "{}")
        self.assertEqual(res_resend.status_code, 409)
        self.assertEqual(res_resend.json()["code"], "invalid_state_transition")

        res_resign = self._post_raw(
            f"/api/proposals/{proposal.id}/sign/",
            json.dumps({"signerName": "Lucas Martin"}),
        )
        self.assertEqual(res_resign.status_code, 409)
        self.assertEqual(res_resign.json()["code"], "invalid_state_transition")


class PublicTokenSigningTests(TestCase):
    def test_make_and_verify_public_token_roundtrip_for_uuid_and_str(self) -> None:
        """make_public_token produces URL-safe signed tokens that verify back to the exact Proposal UUID."""
        proposal_uuid = uuid.uuid4()

        token_from_uuid = make_public_token(proposal_uuid)
        token_from_upper_str = make_public_token(str(proposal_uuid).upper())

        self.assertRegex(token_from_uuid, r"^[A-Za-z0-9_:-]+$")
        self.assertEqual(verify_public_token(token_from_uuid), proposal_uuid)
        self.assertEqual(verify_public_token(f"  {token_from_upper_str}  "), proposal_uuid)

    def test_make_public_token_rejects_invalid_proposal_id(self) -> None:
        """Non-UUID identifiers fail fast with ValidationError instead of signing garbage."""
        for bad_id in ("", "   ", "not-a-uuid", None):
            with self.assertRaises(ValidationError) as ctx:
                make_public_token(bad_id)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.status_code, 400)

    def test_verify_public_token_rejects_tampered_malformed_and_wrong_salt_tokens(self) -> None:
        """Tampered, malformed, empty, or cross-salt tokens raise InvalidTokenError (401)."""
        proposal_uuid = uuid.uuid4()
        valid_token = make_public_token(proposal_uuid)

        tampered_sig = valid_token[:-1] + ("A" if valid_token[-1] != "A" else "B")
        tampered_payload = f"{uuid.uuid4()}:{valid_token.split(':', 1)[1]}"
        wrong_salt_token = TimestampSigner(salt="different.salt.v1").sign(str(proposal_uuid))
        non_uuid_signed = TimestampSigner(salt=PUBLIC_PORTAL_SALT).sign("not-a-uuid")

        for bad_token in ("", "   ", "malformed", tampered_sig, tampered_payload, wrong_salt_token, non_uuid_signed, None):
            with self.assertRaises(InvalidTokenError) as ctx:
                verify_public_token(bad_token)  # type: ignore[arg-type]
            self.assertEqual(ctx.exception.status_code, 401)
            self.assertEqual(ctx.exception.code, "invalid_token")

    def test_verify_public_token_enforces_expiration_and_settings_ttl(self) -> None:
        """Expired tokens raise ExpiredTokenError (401) while tokens within max_age verify cleanly."""
        proposal_uuid = uuid.uuid4()

        with mock.patch("django.core.signing.time.time", return_value=1_700_000_000.0):
            token = make_public_token(proposal_uuid)

        with mock.patch("django.core.signing.time.time", return_value=1_700_000_045.0):
            self.assertEqual(verify_public_token(token, max_age=60), proposal_uuid)

        with mock.patch("django.core.signing.time.time", return_value=1_700_000_065.0):
            with self.assertRaises(ExpiredTokenError) as ctx:
                verify_public_token(token, max_age=60)
            self.assertEqual(ctx.exception.status_code, 401)
            self.assertEqual(ctx.exception.code, "expired_token")

        with override_settings(PUBLIC_PORTAL_TOKEN_MAX_AGE=30):
            with mock.patch("django.core.signing.time.time", return_value=1_700_000_045.0):
                with self.assertRaises(ExpiredTokenError):
                    verify_public_token(token)

    def test_verify_public_token_rejects_rotated_secret_key(self) -> None:
        """Tokens signed under a previous SECRET_KEY are rejected with InvalidTokenError."""
        proposal_uuid = uuid.uuid4()
        with override_settings(SECRET_KEY="old-signing-secret-key"):
            token = make_public_token(proposal_uuid)

        with override_settings(SECRET_KEY="rotated-new-secret-key"):
            with self.assertRaises(InvalidTokenError):
                verify_public_token(token)


class SettingsHardeningTests(TestCase):
    @staticmethod
    def _load_settings_module(env_overrides: dict[str, str]):
        settings_path = Path(settings.BASE_DIR) / "closeai_backend" / "settings.py"
        spec = importlib.util.spec_from_file_location("_test_closeai_settings", settings_path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, env_overrides, clear=False):
            spec.loader.exec_module(module)
        return module

    def test_caches_configured_with_locmem_and_supports_atomic_roundtrip(self) -> None:
        """Default cache uses LocMemCache with bounded MAX_ENTRIES and supports set/get/incr."""
        default_cache_cfg = settings.CACHES["default"]
        self.assertEqual(
            default_cache_cfg["BACKEND"],
            "django.core.cache.backends.locmem.LocMemCache",
        )
        self.assertGreaterEqual(default_cache_cfg["TIMEOUT"], 1)
        self.assertGreaterEqual(default_cache_cfg["OPTIONS"]["MAX_ENTRIES"], 100)

        cache = caches["default"]
        cache_key = f"closeai-test-{uuid.uuid4()}"
        cache.set(cache_key, 1, timeout=30)
        self.assertEqual(cache.get(cache_key), 1)
        self.assertEqual(cache.incr(cache_key), 2)
        cache.delete(cache_key)
        self.assertIsNone(cache.get(cache_key))

    def test_structured_logging_configuration_and_format(self) -> None:
        """LOGGING configures structured key=value format and non-propagating app loggers."""
        logging_cfg = settings.LOGGING
        self.assertEqual(logging_cfg["version"], 1)
        self.assertFalse(logging_cfg["disable_existing_loggers"])
        self.assertIn("structured", logging_cfg["formatters"])
        fmt = logging_cfg["formatters"]["structured"]["format"]
        for token in ("level=%(levelname)s", "logger=%(name)s", "message=%(message)s"):
            self.assertIn(token, fmt)

        for logger_name in ("django", "django.request", "closeai", "proposals"):
            self.assertIn(logger_name, logging_cfg["loggers"])
            self.assertFalse(logging_cfg["loggers"][logger_name]["propagate"])

        formatter = logging.Formatter(
            fmt=fmt,
            datefmt=logging_cfg["formatters"]["structured"]["datefmt"],
        )
        record = logging.LogRecord(
            name="proposals",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="proposal_signed",
            args=(),
            exc_info=None,
        )
        rendered = formatter.format(record)
        self.assertIn("level=INFO logger=proposals", rendered)
        self.assertIn("message=proposal_signed", rendered)

    def test_env_parsers_enforce_bounds_and_safe_fallbacks(self) -> None:
        """Boolean, integer, and CSV environment parsers handle invalid values safely."""
        from closeai_backend import settings as live_settings

        with mock.patch.dict(os.environ, {"_TEST_BOOL": " true ", "_TEST_INT": "0", "_TEST_CSV": " , "}, clear=False):
            self.assertTrue(live_settings._parse_bool_env("_TEST_BOOL", False))
            self.assertEqual(live_settings._parse_int_env("_TEST_INT", 120, minimum=1), 120)
            self.assertEqual(
                live_settings._parse_csv_env("_TEST_CSV", ["http://localhost:4200"]),
                ["http://localhost:4200"],
            )

        with mock.patch.dict(os.environ, {"_TEST_BOOL": "off", "_TEST_INT": "not-an-int"}, clear=False):
            self.assertFalse(live_settings._parse_bool_env("_TEST_BOOL", True))
            self.assertEqual(live_settings._parse_int_env("_TEST_INT", 60, minimum=1), 60)

        with mock.patch.dict(os.environ, {"_TEST_BOOL": "maybe", "_TEST_INT": "45"}, clear=False):
            self.assertTrue(live_settings._parse_bool_env("_TEST_BOOL", True))
            self.assertEqual(live_settings._parse_int_env("_TEST_INT", 60, minimum=1), 45)

    def test_settings_loads_cors_rate_limit_cache_and_logging_from_environment(self) -> None:
        """Environment variables cleanly configure production CORS, Rate-Limit, Cache, and Logging."""
        mod = self._load_settings_module(
            {
                "DJANGO_DEBUG": "0",
                "DJANGO_ALLOWED_HOSTS": "api.closeai.io, closeai.internal",
                "CORS_ALLOWED_ORIGINS": "https://app.closeai.io, https://portal.closeai.io",
                "CORS_ALLOW_ALL_ORIGINS": "false",
                "RATE_LIMIT_ENABLED": "1",
                "RATE_LIMIT_REQUESTS": "250",
                "RATE_LIMIT_WINDOW_SECONDS": "120",
                "RATE_LIMIT_EXEMPT_PATHS": "/api/health/, /api/schema/",
                "CACHE_DEFAULT_TIMEOUT": "600",
                "CACHE_MAX_ENTRIES": "10000",
                "PUBLIC_PORTAL_TOKEN_MAX_AGE": "86400",
                "DJANGO_LOG_LEVEL": "warning",
            }
        )

        self.assertFalse(mod.DEBUG)
        self.assertEqual(mod.ALLOWED_HOSTS, ["api.closeai.io", "closeai.internal"])
        self.assertEqual(
            mod.CORS_ALLOWED_ORIGINS,
            ["https://app.closeai.io", "https://portal.closeai.io"],
        )
        self.assertFalse(mod.CORS_ALLOW_ALL_ORIGINS)
        self.assertTrue(mod.RATE_LIMIT_ENABLED)
        self.assertEqual(mod.RATE_LIMIT_REQUESTS, 250)
        self.assertEqual(mod.RATE_LIMIT_WINDOW_SECONDS, 120)
        self.assertEqual(mod.RATE_LIMIT_EXEMPT_PATHS, ["/api/health/", "/api/schema/"])
        self.assertEqual(mod.CACHES["default"]["TIMEOUT"], 600)
        self.assertEqual(mod.CACHES["default"]["OPTIONS"]["MAX_ENTRIES"], 10000)
        self.assertEqual(mod.PUBLIC_PORTAL_TOKEN_MAX_AGE, 86400)
        self.assertEqual(mod.LOG_LEVEL, "WARNING")
        self.assertEqual(mod.LOGGING["loggers"]["proposals"]["level"], "WARNING")

    def test_settings_invalid_log_level_and_production_defaults(self) -> None:
        """Invalid DJANGO_LOG_LEVEL falls back to INFO and DEBUG=0 restricts default hosts & CORS."""
        mod = self._load_settings_module(
            {
                "DJANGO_DEBUG": "false",
                "DJANGO_LOG_LEVEL": "VERBOSE",
                "DJANGO_ALLOWED_HOSTS": "",
                "CORS_ALLOW_ALL_ORIGINS": "",
            }
        )

        self.assertFalse(mod.DEBUG)
        self.assertEqual(mod.ALLOWED_HOSTS, ["localhost", "127.0.0.1"])
        self.assertFalse(mod.CORS_ALLOW_ALL_ORIGINS)
        self.assertEqual(mod.LOG_LEVEL, "INFO")


class ProposalServicesAndAuditTests(TestCase):
    def test_explicit_fsm_transitions_and_disallowed_paths(self) -> None:
        """Explicit FSM permits valid lifecycle jumps and blocks invalid ones with 409 Conflict."""
        from proposals.services import ALLOWED_TRANSITIONS, assert_transition, can_transition

        self.assertIn(Proposal.Status.SENT, ALLOWED_TRANSITIONS[Proposal.Status.DRAFT])
        self.assertIn(Proposal.Status.SIGNED, ALLOWED_TRANSITIONS[Proposal.Status.DRAFT])
        self.assertTrue(can_transition(Proposal.Status.DRAFT, Proposal.Status.SENT))
        self.assertTrue(can_transition(Proposal.Status.SENT, Proposal.Status.SENT))
        self.assertTrue(can_transition(Proposal.Status.SENT, Proposal.Status.SIGNED))
        self.assertTrue(can_transition(Proposal.Status.SIGNED, Proposal.Status.DEPOSIT_PAID))

        self.assertFalse(can_transition(Proposal.Status.DRAFT, Proposal.Status.DEPOSIT_PAID))
        self.assertFalse(can_transition(Proposal.Status.SIGNED, Proposal.Status.SENT))
        self.assertFalse(can_transition(Proposal.Status.DEPOSIT_PAID, Proposal.Status.SIGNED))

        signed_proposal = Proposal.objects.create(
            reference="CL-2026-970",
            title="FSM Check",
            client_name="Diane Kouam",
            status=Proposal.Status.SIGNED,
        )
        with self.assertRaises(InvalidStateTransitionError) as ctx:
            assert_transition(signed_proposal, Proposal.Status.SENT)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.details["current_status"], Proposal.Status.SIGNED)
        self.assertEqual(ctx.exception.details["target_status"], Proposal.Status.SENT)

    def test_signature_hash_is_deterministic_tamper_evident_and_persisted_on_sign(self) -> None:
        """Signing computes SHA-256 hash, validates signature_image, stores client IP, and increments version."""
        from proposals.services import compute_signature_hash

        digest_a = compute_signature_hash(
            proposal_id="11111111-1111-1111-1111-111111111111",
            reference="CL-2026-971",
            total=Decimal("12000.00"),
            currency="EUR",
            signer_name="Amine Haddad",
            signed_at_iso="2026-12-28T16:00:00+00:00",
            signed_ip="203.0.113.9",
            signature_image="data:image/png;base64,iVBORw0KGgo=",
        )
        digest_b = compute_signature_hash(
            proposal_id="11111111-1111-1111-1111-111111111111",
            reference="CL-2026-971",
            total=Decimal("12000.00"),
            currency="EUR",
            signer_name="Amine Haddad",
            signed_at_iso="2026-12-28T16:00:00+00:00",
            signed_ip="203.0.113.9",
            signature_image="data:image/png;base64,iVBORw0KGgo=",
        )
        digest_tampered = compute_signature_hash(
            proposal_id="11111111-1111-1111-1111-111111111111",
            reference="CL-2026-971",
            total=Decimal("12001.00"),
            currency="EUR",
            signer_name="Amine Haddad",
            signed_at_iso="2026-12-28T16:00:00+00:00",
            signed_ip="203.0.113.9",
            signature_image="data:image/png;base64,iVBORw0KGgo=",
        )
        self.assertEqual(digest_a, digest_b)
        self.assertRegex(digest_a, r"^[0-9a-f]{64}$")
        self.assertNotEqual(digest_a, digest_tampered)

        proposal = Proposal.objects.create(
            reference="CL-2026-971",
            title="Signed Contract",
            client_name="Amine Haddad",
            currency=Proposal.Currency.EUR,
            tax_rate=Decimal("20.00"),
            status=Proposal.Status.SENT,
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Architecture",
            quantity=Decimal("1.00"),
            unit_price=Decimal("5000.00"),
        )

        # Reject non-image data URI payload
        bad_res = self.client.post(
            f"/api/proposals/{proposal.id}/sign/",
            data=json.dumps(
                {
                    "signerName": "Amine Haddad",
                    "signatureImage": "data:text/html;base64,PHNjcmlwdD4=",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(bad_res.status_code, 400)
        self.assertEqual(bad_res.json()["code"], "validation_error")

        # Valid sign request with X-Forwarded-For and PNG data URI
        sig_uri = "data:image/png;base64,iVBORw0KGgo="
        ok_res = self.client.post(
            f"/api/proposals/{proposal.id}/sign/",
            data=json.dumps({"signerName": "Amine Haddad", "signatureImage": sig_uri}),
            content_type="application/json",
            HTTP_X_FORWARDED_FOR="198.51.100.77, 10.0.0.1",
        )
        self.assertEqual(ok_res.status_code, 200)
        data = ok_res.json()
        self.assertEqual(data["status"], Proposal.Status.SIGNED)
        self.assertEqual(data["signed_ip"], "198.51.100.77")
        self.assertEqual(data["signature_image"], sig_uri)
        self.assertRegex(data["signature_hash"], r"^[0-9a-f]{64}$")
        self.assertEqual(data["version"], 2)

        expected_hash = compute_signature_hash(
            proposal_id=str(proposal.id),
            reference=proposal.reference,
            total=Decimal("6000.00"),
            currency="EUR",
            signer_name="Amine Haddad",
            signed_at_iso=data["signed_at"],
            signed_ip="198.51.100.77",
            signature_image=sig_uri,
        )
        self.assertEqual(data["signature_hash"], expected_hash)

    def test_lifecycle_records_immutable_proposal_events_and_rolls_back_atomically(self) -> None:
        """Full lifecycle appends CREATED, SENT, SIGNED, DEPOSIT_PAID events and rolls back on failure."""
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
            gen_res = self.client.post(
                "/api/proposals/generate/",
                data=json.dumps(
                    {
                        "notes": "Discovery call for SaaS billing portal, target budget 10,000 EUR.",
                        "client_name": "Nora Chevalier",
                        "client_company": "Novapay",
                        "currency": "EUR",
                    }
                ),
                content_type="application/json",
                REMOTE_ADDR="192.0.2.15",
            )
        self.assertEqual(gen_res.status_code, 201)
        proposal_id = gen_res.json()["id"]

        # Send (DRAFT -> SENT) and idempotent re-send
        send_res_1 = self.client.post(f"/api/proposals/{proposal_id}/send/", data="{}", content_type="application/json")
        self.assertEqual(send_res_1.status_code, 200)
        self.assertIsNotNone(send_res_1.json()["sent_at"])
        self.assertEqual(send_res_1.json()["version"], 2)

        send_res_2 = self.client.post(f"/api/proposals/{proposal_id}/send/", data="{}", content_type="application/json")
        self.assertEqual(send_res_2.status_code, 200)
        self.assertEqual(send_res_2.json()["version"], 2)

        # Atomic rollback check: if ProposalEvent creation fails during sign, status stays SENT
        from proposals import services as proposal_services

        with mock.patch.object(
            proposal_services,
            "record_proposal_event",
            side_effect=RuntimeError("simulated audit failure"),
        ):
            with self.assertRaises(RuntimeError):
                proposal_services.sign_proposal(
                    proposal_id,
                    signer_name="Nora Chevalier",
                    client_ip="192.0.2.15",
                )

        proposal_after_rollback = Proposal.objects.get(pk=proposal_id)
        self.assertEqual(proposal_after_rollback.status, Proposal.Status.SENT)
        self.assertEqual(proposal_after_rollback.version, 2)
        self.assertEqual(proposal_after_rollback.signature_hash, "")

        # Verify select_for_update() is used inside service mutations
        orig_select_for_update = Proposal.objects.select_for_update
        lock_calls = 0

        def _counting_lock(*args, **kwargs):
            nonlocal lock_calls
            lock_calls += 1
            return orig_select_for_update(*args, **kwargs)

        with mock.patch.object(Proposal.objects, "select_for_update", side_effect=_counting_lock):
            sign_res = self.client.post(
                f"/api/proposals/{proposal_id}/sign/",
                data=json.dumps({"signerName": "Nora Chevalier"}),
                content_type="application/json",
            )
            self.assertEqual(sign_res.status_code, 200)
            pay_res = self.client.post(
                f"/api/proposals/{proposal_id}/pay-deposit/",
                data="{}",
                content_type="application/json",
            )
            self.assertEqual(pay_res.status_code, 200)

        self.assertEqual(lock_calls, 2)
        self.assertEqual(pay_res.json()["version"], 4)

        events = list(
            ProposalEvent.objects.filter(proposal_id=proposal_id)
            .order_by("created_at", "id")
            .values_list("event_type", "actor", "payload")
        )
        event_types = [e[0] for e in events]
        self.assertEqual(
            event_types,
            [
                ProposalEvent.EventType.CREATED,
                ProposalEvent.EventType.SENT,
                ProposalEvent.EventType.SENT,
                ProposalEvent.EventType.SIGNED,
                ProposalEvent.EventType.DEPOSIT_PAID,
            ],
        )
        # Two SENT events may share identical microsecond timestamps on SQLite/Windows.
        self.assertCountEqual(
            [events[1][2]["idempotent"], events[2][2]["idempotent"]],
            [False, True],
        )
        self.assertEqual(events[3][1], "Nora Chevalier")
        self.assertIn("signature_hash", events[3][2])
        self.assertEqual(events[4][2]["deposit_percent"], 30)


class ReferenceGenerationAndDuplicateTests(TestCase):
    def test_generate_reference_handles_suffixed_refs_and_contention_attempts(self) -> None:
        """generate_reference parses suffixed references and generates collision-safe references."""
        first = generate_reference()
        self.assertRegex(first, r"^CL-\d{4}-001$")

        Proposal.objects.create(
            reference=first,
            title="Existing Deal",
            client_name="Claire Moreau",
        )
        suffixed_ref = f"{first}-ABCD"
        Proposal.objects.create(
            reference=suffixed_ref,
            title="Contended Deal",
            client_name="Claire Moreau",
        )

        next_seq = generate_reference()
        self.assertRegex(next_seq, r"^CL-\d{4}-002$")

        # Contention attempt > 0 yields a suffixed token not present in DB and within 32 chars.
        contended = generate_reference(attempt=1)
        self.assertRegex(contended, r"^CL-\d{4}-\d{3}-[0-9A-F]{4}$")
        self.assertLessEqual(len(contended), 32)
        self.assertNotIn(contended, {first, suffixed_ref})

    def test_generate_proposal_retries_on_reference_integrity_collision(self) -> None:
        """_create_proposal_with_unique_reference recovers cleanly from concurrent reference collision."""
        year = 2026
        colliding_ref = f"CL-{year}-991"
        Proposal.objects.create(
            reference=colliding_ref,
            title="Winner Deal",
            client_name="Alice",
        )

        calls = 0

        def _flaky_generate_reference(*, attempt: int = 0, max_attempts: int = 8) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                return colliding_ref
            return f"CL-{year}-992-SAFE"

        with mock.patch("proposals.services.generate_reference", side_effect=_flaky_generate_reference):
            proposal, _ = generate_proposal(
                notes="Build a billing dashboard for 10,000 EUR",
                client_name="Bob Martin",
                currency=Proposal.Currency.EUR,
            )

        self.assertEqual(calls, 2)
        self.assertEqual(proposal.reference, f"CL-{year}-992-SAFE")
        self.assertEqual(Proposal.objects.filter(reference=colliding_ref).count(), 1)

    def test_duplicate_endpoint_clones_items_resets_lifecycle_and_logs_events(self) -> None:
        """POST /api/proposals/<uuid>/duplicate/ clones items/milestones into a fresh DRAFT."""
        source = Proposal.objects.create(
            reference="CL-2026-501",
            title="Enterprise AI Copilot Rollout",
            client_name="Elena Rostova",
            client_company="Vanguard Systems",
            client_email="elena@vanguard.example",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.DEPOSIT_PAID,
            executive_summary="Full enterprise rollout summary.",
            deliverables=["Architecture blueprint", "RAG copilot"],
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            validity_days=21,
            source_notes="Confidential internal call notes.",
            signed_by_name="Elena Rostova",
            signature_image="data:image/png;base64,iVBORw0KGgo=",
            signature_hash="a" * 64,
            view_count=14,
            version=4,
        )
        LineItem.objects.create(
            proposal=source,
            title="Discovery & Spec",
            description="Architecture workshop",
            quantity=Decimal("2.00"),
            unit_price=Decimal("1500.00"),
        )
        LineItem.objects.create(
            proposal=source,
            title="AI Implementation",
            description="Model routing & guardrails",
            quantity=Decimal("1.00"),
            unit_price=Decimal("7000.00"),
        )
        Milestone.objects.create(proposal=source, title="Deposit", due_offset="Upon signature", percentage=30)
        Milestone.objects.create(proposal=source, title="Beta", due_offset="Week 2", percentage=40)
        Milestone.objects.create(proposal=source, title="Go-live", due_offset="Week 4", percentage=30)

        res = self.client.post(f"/api/proposals/{source.id}/duplicate/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 201)
        payload = res.json()

        self.assertNotEqual(payload["id"], str(source.id))
        self.assertNotEqual(payload["reference"], source.reference)
        self.assertEqual(payload["title"], "Enterprise AI Copilot Rollout (Copy)")
        self.assertEqual(payload["status"], Proposal.Status.DRAFT)
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["view_count"], 0)
        self.assertIsNone(payload["sent_at"])
        self.assertIsNone(payload["signed_at"])
        self.assertEqual(payload["signed_by_name"], "")
        self.assertEqual(payload["signature_image"], "")
        self.assertEqual(payload["signature_hash"], "")
        self.assertIsNone(payload["deposit_paid_at"])
        self.assertEqual(payload["subtotal"], 10000.0)
        self.assertEqual(payload["tax"], 2000.0)
        self.assertEqual(payload["total"], 12000.0)
        self.assertEqual(payload["deposit_amount"], 3600.0)
        self.assertEqual(len(payload["line_items"]), 2)
        self.assertEqual(len(payload["milestones"]), 3)
        self.assertEqual(payload["deliverables"], ["Architecture blueprint", "RAG copilot"])

        # Source remains untouched in DEPOSIT_PAID with its original signature & totals.
        source.refresh_from_db()
        self.assertEqual(source.status, Proposal.Status.DEPOSIT_PAID)
        self.assertEqual(source.version, 4)
        self.assertEqual(source.signature_hash, "a" * 64)

        source_events = list(source.events.values_list("event_type", "payload"))
        self.assertEqual(len(source_events), 1)
        self.assertEqual(source_events[0][0], ProposalEvent.EventType.DUPLICATED)
        self.assertEqual(source_events[0][1]["duplicated_to_id"], payload["id"])

        dup_events = list(ProposalEvent.objects.filter(proposal_id=payload["id"]).values_list("event_type", "payload"))
        self.assertEqual(len(dup_events), 1)
        self.assertEqual(dup_events[0][0], ProposalEvent.EventType.CREATED)
        self.assertEqual(dup_events[0][1]["duplicated_from_id"], str(source.id))

        # 404 on unknown UUID and 405 on GET
        missing_res = self.client.post(f"/api/proposals/{uuid.uuid4()}/duplicate/", data="{}", content_type="application/json")
        self.assertEqual(missing_res.status_code, 404)
        self.assertEqual(missing_res.json()["code"], "proposal_not_found")

        get_res = self.client.get(f"/api/proposals/{source.id}/duplicate/")
        self.assertEqual(get_res.status_code, 405)

        # Direct service call also truncates overly long titles safely within 255 chars
        long_source = Proposal.objects.create(
            reference="CL-2026-599",
            title="X" * 255,
            client_name="Long Title Client",
        )
        long_dup = duplicate_proposal(long_source.id)
        self.assertEqual(len(long_dup.title), 255)
        self.assertTrue(long_dup.title.endswith(" (Copy)"))


class ProposalPatchLiveEditTests(TestCase):
    def _patch_json(self, url: str, data: dict, **extra):
        return self.client.patch(
            url,
            data=json.dumps(data),
            content_type="application/json",
            **extra,
        )

    def _create_editable_proposal(self, *, status: str = Proposal.Status.DRAFT) -> Proposal:
        proposal = Proposal.objects.create(
            reference="CL-2026-701",
            title="Initial Scope",
            client_name="Sophie Laurent",
            client_company="Atelier Helix",
            client_email="sophie@helix.example",
            currency=Proposal.Currency.EUR,
            status=status,
            executive_summary="Initial summary",
            deliverables=["Deliverable A"],
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            validity_days=14,
            source_notes="Initial private notes",
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Discovery",
            description="Initial workshop",
            quantity=Decimal("1.00"),
            unit_price=Decimal("2000.00"),
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Deposit",
            due_offset="Upon signature",
            percentage=30,
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Beta",
            due_offset="Week 2",
            percentage=40,
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Launch",
            due_offset="Week 4",
            percentage=30,
        )
        return proposal

    def test_patch_updates_metadata_line_items_milestones_and_logs_event(self) -> None:
        """PATCH updates metadata, line_items, and 100%-sum milestones, bumps version, and logs UPDATED event."""
        proposal = self._create_editable_proposal(status=Proposal.Status.DRAFT)

        res = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {
                "expected_version": 1,
                "title": "Refined AI Platform Scope",
                "client_name": "Sophie Laurent-Morel",
                "client_company": "Helix Group",
                "client_email": "s.laurent@helix.io",
                "currency": "USD",
                "executive_summary": "Updated executive summary.",
                "notes": "Updated internal margin notes.",
                "deliverables": ["Architecture Spec", "Core API", "  "],
                "tax_rate": "10.00",
                "deposit_percent": 40,
                "validity_days": 30,
                "line_items": [
                    {
                        "title": "Architecture Blueprint",
                        "description": "System design",
                        "quantity": "2",
                        "unit_price": "1500.00",
                    },
                    {
                        "title": "Engineering Sprint",
                        "description": "Fullstack delivery",
                        "days": 4,
                        "daily_rate": 1250,
                    },
                ],
                "milestones": [
                    {"title": "Kickoff", "due_offset": "Upon signature", "percentage": 40},
                    {"title": "Final Go-Live", "dueOffset": "Week 3", "percentage": 60},
                ],
            },
            REMOTE_ADDR="198.51.100.55",
        )

        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["version"], 2)
        self.assertEqual(body["title"], "Refined AI Platform Scope")
        self.assertEqual(body["client_name"], "Sophie Laurent-Morel")
        self.assertEqual(body["client_company"], "Helix Group")
        self.assertEqual(body["client_email"], "s.laurent@helix.io")
        self.assertEqual(body["currency"], "USD")
        self.assertEqual(body["executive_summary"], "Updated executive summary.")
        self.assertEqual(body["source_notes"], "Updated internal margin notes.")
        self.assertEqual(body["deliverables"], ["Architecture Spec", "Core API"])
        self.assertEqual(body["tax_rate"], 10.0)
        self.assertEqual(body["deposit_percent"], 40)
        self.assertEqual(body["validity_days"], 30)

        # Subtotal = 2*1500 + 4*1250 = 8000; tax 10% = 800; total = 8800; deposit 40% = 3520
        self.assertEqual(body["subtotal"], 8000.0)
        self.assertEqual(body["tax"], 800.0)
        self.assertEqual(body["total"], 8800.0)
        self.assertEqual(body["deposit_amount"], 3520.0)
        self.assertEqual(len(body["line_items"]), 2)
        self.assertEqual(len(body["milestones"]), 2)
        self.assertEqual([m["percentage"] for m in body["milestones"]], [40, 60])
        self.assertEqual([m["amount"] for m in body["milestones"]], [3520.0, 5280.0])

        events = list(proposal.events.all())
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, ProposalEvent.EventType.UPDATED)
        self.assertEqual(events[0].ip_address, "198.51.100.55")
        self.assertEqual(events[0].payload["version"], 2)
        self.assertIn("line_items", events[0].payload["updated_fields"])
        self.assertIn("milestones", events[0].payload["updated_fields"])

    def test_patch_allows_partial_update_on_sent_proposal_and_preserves_other_fields(self) -> None:
        """Partial PATCH on SENT proposal updates only targeted fields and preserves milestones."""
        proposal = self._create_editable_proposal(status=Proposal.Status.SENT)

        res = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {
                "expectedVersion": 1,
                "lineItems": [
                    {"title": "Advisory Retainer", "quantity": 3, "unitPrice": 1000},
                ],
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], Proposal.Status.SENT)
        self.assertEqual(body["version"], 2)
        self.assertEqual(body["title"], "Initial Scope")
        self.assertEqual(body["subtotal"], 3000.0)
        self.assertEqual(len(body["line_items"]), 1)
        self.assertEqual(len(body["milestones"]), 3)

    def test_patch_enforces_milestone_100_percent_and_field_validation(self) -> None:
        """Milestones not summing to 100% and invalid field payloads return 400 without DB mutation."""
        proposal = self._create_editable_proposal()

        # Sum != 100
        res_bad_sum = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {
                "milestones": [
                    {"title": "Deposit", "percentage": 30},
                    {"title": "Final", "percentage": 50},
                ]
            },
        )
        self.assertEqual(res_bad_sum.status_code, 400)
        self.assertEqual(res_bad_sum.json()["code"], "validation_error")
        self.assertEqual(res_bad_sum.json()["details"]["total_percentage"], 80)

        # Empty milestones list
        res_empty_ms = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {"milestones": []},
        )
        self.assertEqual(res_empty_ms.status_code, 400)

        # Fractional percentage
        res_float_ms = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {
                "milestones": [
                    {"title": "A", "percentage": 33.5},
                    {"title": "B", "percentage": 66.5},
                ]
            },
        )
        self.assertEqual(res_float_ms.status_code, 400)

        # Invalid email, currency, negative line item, status override, invalid expected_version, empty payload
        for bad_payload in (
            {"client_email": "not-an-email"},
            {"currency": "GBP"},
            {"title": "   "},
            {"line_items": [{"title": "Bad Item", "quantity": -1, "unit_price": 100}]},
            {"tax_rate": "105.00"},
            {"validity_days": 0},
            {"status": Proposal.Status.SIGNED},
            {"expected_version": 0},
            {"expected_version": "abc"},
            {},
        ):
            res_invalid = self._patch_json(f"/api/proposals/{proposal.id}/", bad_payload)
            self.assertEqual(res_invalid.status_code, 400, msg=f"Expected 400 for {bad_payload}")

        proposal.refresh_from_db()
        self.assertEqual(proposal.version, 1)
        self.assertEqual(proposal.milestones.count(), 3)
        self.assertEqual(proposal.events.count(), 0)

    def test_patch_enforces_optimistic_locking_and_post_signature_lock(self) -> None:
        """Stale expected_version returns 409 version_conflict; SIGNED/DEPOSIT_PAID returns 409 proposal_locked."""
        proposal = self._create_editable_proposal(status=Proposal.Status.DRAFT)

        # Bump version from 1 -> 2
        ok_res = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {"expected_version": 1, "title": "Version 2 Title"},
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertEqual(ok_res.json()["version"], 2)

        # Stale expected_version=1 must fail with 409 version_conflict
        stale_res = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {"expected_version": 1, "title": "Stale Overwrite"},
        )
        self.assertEqual(stale_res.status_code, 409)
        stale_body = stale_res.json()
        self.assertEqual(stale_body["code"], "version_conflict")
        self.assertEqual(stale_body["details"]["expected_version"], 1)
        self.assertEqual(stale_body["details"]["current_version"], 2)

        proposal.refresh_from_db()
        self.assertEqual(proposal.title, "Version 2 Title")
        self.assertEqual(proposal.version, 2)

        # Sign proposal -> SIGNED must reject PATCH with 409 proposal_locked
        sign_res = self.client.post(
            f"/api/proposals/{proposal.id}/sign/",
            data=json.dumps({"signerName": "Sophie Laurent"}),
            content_type="application/json",
        )
        self.assertEqual(sign_res.status_code, 200)

        locked_signed_res = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {"expected_version": 3, "title": "Post-sign Tamper"},
        )
        self.assertEqual(locked_signed_res.status_code, 409)
        self.assertEqual(locked_signed_res.json()["code"], "proposal_locked")

        # Pay deposit -> DEPOSIT_PAID must also reject PATCH with 409 proposal_locked
        pay_res = self.client.post(
            f"/api/proposals/{proposal.id}/pay-deposit/",
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(pay_res.status_code, 200)

        locked_paid_res = self._patch_json(
            f"/api/proposals/{proposal.id}/",
            {"title": "Post-deposit Tamper"},
        )
        self.assertEqual(locked_paid_res.status_code, 409)
        self.assertEqual(locked_paid_res.json()["code"], "proposal_locked")

        # Unknown UUID returns 404
        missing_res = self._patch_json(
            f"/api/proposals/{uuid.uuid4()}/",
            {"title": "Missing"},
        )
        self.assertEqual(missing_res.status_code, 404)
        self.assertEqual(missing_res.json()["code"], "proposal_not_found")

        # OpenAPI schema includes PATCH operation
        schema_res = self.client.get("/api/schema/")
        self.assertIn("patch", schema_res.json()["paths"]["/api/proposals/{id}/"])


class ProposalEventsAndSerializationTests(TestCase):
    def test_to_dict_includes_public_token_and_events_count_while_to_public_dict_excludes_them(
        self,
    ) -> None:
        """to_dict() includes verifiable public_token and events_count; to_public_dict() omits internal/minted fields."""
        proposal = Proposal.objects.create(
            reference="CL-2026-801",
            title="Serialization Audit",
            client_name="Claire Moreau",
            source_notes="Confidential internal notes.",
            signed_ip="203.0.113.10",
        )
        ProposalEvent.objects.create(
            proposal=proposal,
            event_type=ProposalEvent.EventType.CREATED,
            actor="studio",
        )
        ProposalEvent.objects.create(
            proposal=proposal,
            event_type=ProposalEvent.EventType.SENT,
            actor="studio",
        )

        full_dict = proposal.to_dict()
        self.assertEqual(full_dict["events_count"], 2)
        self.assertEqual(verify_public_token(full_dict["public_token"]), proposal.id)

        public_dict = proposal.to_public_dict()
        self.assertNotIn("source_notes", public_dict)
        self.assertNotIn("signed_ip", public_dict)
        self.assertNotIn("public_token", public_dict)
        self.assertNotIn("events_count", public_dict)

    def test_list_and_patch_include_accurate_events_count_without_n_plus_one(self) -> None:
        """GET /api/proposals/ annotates events_count with constant queries and PATCH increments events_count."""
        p1 = Proposal.objects.create(reference="CL-2026-802", title="Deal 1", client_name="A")
        p2 = Proposal.objects.create(reference="CL-2026-803", title="Deal 2", client_name="B")
        p3 = Proposal.objects.create(reference="CL-2026-804", title="Deal 3", client_name="C")

        ProposalEvent.objects.create(proposal=p1, event_type=ProposalEvent.EventType.CREATED)
        ProposalEvent.objects.create(proposal=p1, event_type=ProposalEvent.EventType.SENT)
        ProposalEvent.objects.create(proposal=p2, event_type=ProposalEvent.EventType.CREATED)

        with self.assertNumQueries(4):
            # 1) Proposal.objects.exists() in seed_sample_proposals()
            # 2) Annotated Proposal list query
            # 3) Prefetch line_items
            # 4) Prefetch milestones
            list_res = self.client.get("/api/proposals/")

        self.assertEqual(list_res.status_code, 200)
        by_id = {item["id"]: item for item in list_res.json()["proposals"]}
        self.assertEqual(by_id[str(p1.id)]["events_count"], 2)
        self.assertEqual(by_id[str(p2.id)]["events_count"], 1)
        self.assertEqual(by_id[str(p3.id)]["events_count"], 0)
        self.assertEqual(verify_public_token(by_id[str(p1.id)]["public_token"]), p1.id)

        patch_res = self.client.patch(
            f"/api/proposals/{p1.id}/",
            data=json.dumps({"expected_version": 1, "title": "Deal 1 Updated"}),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["events_count"], 3)

    def test_proposal_events_endpoint_timeline_filters_ordering_and_errors(self) -> None:
        """GET /api/proposals/<uuid>/events/ returns immutable audit timeline with filtering, ordering, and limits."""
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
            gen_res = self.client.post(
                "/api/proposals/generate/",
                data=json.dumps(
                    {
                        "notes": "Discovery call for analytics cockpit, budget 12,000 EUR.",
                        "client_name": "Nadia Benali",
                        "client_company": "Atlas Ops",
                        "currency": "EUR",
                    }
                ),
                content_type="application/json",
            )
        self.assertEqual(gen_res.status_code, 201)
        proposal_id = gen_res.json()["id"]
        self.assertEqual(gen_res.json()["events_count"], 1)

        self.assertEqual(
            self.client.patch(
                f"/api/proposals/{proposal_id}/",
                data=json.dumps({"title": "Atlas Analytics Platform"}),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(f"/api/proposals/{proposal_id}/send/", data="{}", content_type="application/json").status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/proposals/{proposal_id}/sign/",
                data=json.dumps({"signerName": "Nadia Benali"}),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                f"/api/proposals/{proposal_id}/pay-deposit/",
                data="{}",
                content_type="application/json",
            ).status_code,
            200,
        )

        # Default timeline (desc)
        res_all = self.client.get(f"/api/proposals/{proposal_id}/events/")
        self.assertEqual(res_all.status_code, 200)
        body = res_all.json()
        self.assertEqual(body["proposal_id"], proposal_id)
        self.assertEqual(body["count"], 5)
        self.assertEqual(body["total_count"], 5)
        self.assertEqual(len(body["events"]), 5)

        # Chronological ordering (asc) and limit pagination metadata
        res_asc_limit = self.client.get(f"/api/proposals/{proposal_id}/events/?order=asc&limit=2")
        self.assertEqual(res_asc_limit.status_code, 200)
        asc_body = res_asc_limit.json()
        self.assertEqual(asc_body["count"], 2)
        self.assertEqual(asc_body["total_count"], 5)
        self.assertEqual(
            [ev["event_type"] for ev in asc_body["events"]],
            [ProposalEvent.EventType.CREATED, ProposalEvent.EventType.UPDATED],
        )

        # Event type filtering (case-insensitive)
        res_signed = self.client.get(f"/api/proposals/{proposal_id}/events/?event_type=signed")
        self.assertEqual(res_signed.status_code, 200)
        signed_body = res_signed.json()
        self.assertEqual(signed_body["count"], 1)
        self.assertEqual(signed_body["total_count"], 1)
        self.assertEqual(signed_body["events"][0]["event_type"], ProposalEvent.EventType.SIGNED)
        self.assertEqual(signed_body["events"][0]["actor"], "Nadia Benali")

        # Validation errors for bad query params
        for bad_qs in (
            "event_type=UNKNOWN",
            "order=sideways",
            "limit=0",
            "limit=201",
            "limit=abc",
        ):
            bad_res = self.client.get(f"/api/proposals/{proposal_id}/events/?{bad_qs}")
            self.assertEqual(bad_res.status_code, 400, msg=f"Expected 400 for {bad_qs}")
            self.assertEqual(bad_res.json()["code"], "validation_error")

        # 404 on unknown proposal and 405 on POST
        res_404 = self.client.get(f"/api/proposals/{uuid.uuid4()}/events/")
        self.assertEqual(res_404.status_code, 404)
        self.assertEqual(res_404.json()["code"], "proposal_not_found")

        res_405 = self.client.post(f"/api/proposals/{proposal_id}/events/", data="{}", content_type="application/json")
        self.assertEqual(res_405.status_code, 405)

        # OpenAPI schema includes events endpoint
        schema_res = self.client.get("/api/schema/")
        self.assertIn("/api/proposals/{id}/events/", schema_res.json()["paths"])


class PublicPortalEndpointsTests(TestCase):
    def _create_sent_proposal(self) -> Proposal:
        proposal = Proposal.objects.create(
            reference="CL-2026-850",
            title="Autonomous Support Copilot",
            client_name="Lucas Meyer",
            client_company="Nordic Logistics",
            client_email="lucas@nordic.example",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.SENT,
            executive_summary="Automated support triage & escalation.",
            deliverables=["Knowledge base indexing", "Zendesk integration"],
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            validity_days=14,
            source_notes="PRIVATE INTERNAL MARGIN NOTE: 38% target margin.",
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Core RAG Pipeline",
            description="Vector indexing and guardrails",
            quantity=Decimal("1.00"),
            unit_price=Decimal("10000.00"),
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Deposit",
            due_offset="Upon signature",
            percentage=30,
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Staging",
            due_offset="Week 2",
            percentage=40,
        )
        Milestone.objects.create(
            proposal=proposal,
            title="Production",
            due_offset="Week 4",
            percentage=30,
        )
        return proposal

    def test_public_get_tracks_atomic_view_count_logs_viewed_and_strips_private_fields(
        self,
    ) -> None:
        """GET /api/public/proposals/<token>/ increments view_count atomically, logs VIEWED, and strips source_notes."""
        proposal = self._create_sent_proposal()
        token = make_public_token(proposal.id)

        res1 = self.client.get(
            f"/api/public/proposals/{token}/",
            REMOTE_ADDR="198.51.100.42",
        )
        self.assertEqual(res1.status_code, 200)
        body1 = res1.json()
        self.assertEqual(body1["id"], str(proposal.id))
        self.assertEqual(body1["view_count"], 1)
        self.assertIsNotNone(body1["last_viewed_at"])
        self.assertEqual(body1["total"], 12000.0)
        self.assertEqual(body1["deposit_amount"], 3600.0)
        self.assertEqual(len(body1["line_items"]), 1)
        self.assertEqual(len(body1["milestones"]), 3)

        for secret_key in ("source_notes", "signed_ip", "public_token", "events_count"):
            self.assertNotIn(secret_key, body1)

        res2 = self.client.get(
            f"/api/public/proposals/{token}/",
            REMOTE_ADDR="198.51.100.43",
        )
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.json()["view_count"], 2)

        proposal.refresh_from_db()
        self.assertEqual(proposal.view_count, 2)
        self.assertEqual(proposal.source_notes, "PRIVATE INTERNAL MARGIN NOTE: 38% target margin.")

        viewed_events = list(
            ProposalEvent.objects.filter(
                proposal=proposal,
                event_type=ProposalEvent.EventType.VIEWED,
            ).order_by("created_at")
        )
        self.assertEqual(len(viewed_events), 2)
        by_view_count = {ev.payload["view_count"]: ev for ev in viewed_events}
        self.assertEqual(set(by_view_count.keys()), {1, 2})
        self.assertEqual(by_view_count[1].ip_address, "198.51.100.42")
        self.assertEqual(by_view_count[2].ip_address, "198.51.100.43")
        for viewed_event in viewed_events:
            self.assertEqual(viewed_event.actor, "client")
            self.assertEqual(viewed_event.payload["channel"], "public_portal")

    def test_public_sign_and_pay_deposit_flow_enforces_fsm_and_hides_internal_fields(
        self,
    ) -> None:
        """POST /api/public/proposals/<token>/sign/ and /pay-deposit/ enforce FSM and return public projections."""
        proposal = self._create_sent_proposal()
        token = make_public_token(proposal.id)

        # Deposit before signature must fail with 409
        premature_pay = self.client.post(
            f"/api/public/proposals/{token}/pay-deposit/",
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(premature_pay.status_code, 409)
        self.assertEqual(premature_pay.json()["code"], "invalid_state_transition")

        # Missing signerName returns 400
        bad_sign = self.client.post(
            f"/api/public/proposals/{token}/sign/",
            data=json.dumps({"signerName": "   "}),
            content_type="application/json",
        )
        self.assertEqual(bad_sign.status_code, 400)
        self.assertEqual(bad_sign.json()["code"], "missing_field")

        # Binding public signature
        sign_res = self.client.post(
            f"/api/public/proposals/{token}/sign/",
            data=json.dumps(
                {
                    "signerName": "Lucas Meyer",
                    "signatureImage": "data:image/png;base64,iVBORw0KGgo=",
                }
            ),
            content_type="application/json",
            REMOTE_ADDR="203.0.113.77",
        )
        self.assertEqual(sign_res.status_code, 200)
        signed_body = sign_res.json()
        self.assertEqual(signed_body["status"], Proposal.Status.SIGNED)
        self.assertEqual(signed_body["signed_by_name"], "Lucas Meyer")
        self.assertEqual(len(signed_body["signature_hash"]), 64)
        self.assertNotIn("source_notes", signed_body)
        self.assertNotIn("signed_ip", signed_body)

        proposal.refresh_from_db()
        self.assertEqual(proposal.signed_ip, "203.0.113.77")

        # Public deposit payment
        pay_res = self.client.post(
            f"/api/public/proposals/{token}/pay-deposit/",
            data="{}",
            content_type="application/json",
            REMOTE_ADDR="203.0.113.77",
        )
        self.assertEqual(pay_res.status_code, 200)
        paid_body = pay_res.json()
        self.assertEqual(paid_body["status"], Proposal.Status.DEPOSIT_PAID)
        self.assertIsNotNone(paid_body["deposit_paid_at"])
        self.assertNotIn("source_notes", paid_body)
        self.assertNotIn("signed_ip", paid_body)

        events = list(
            ProposalEvent.objects.filter(proposal=proposal).order_by("created_at")
        )
        # Signed and deposit-paid events may share identical microsecond timestamps on SQLite/Windows.
        self.assertCountEqual(
            [event.event_type for event in events],
            [ProposalEvent.EventType.SIGNED, ProposalEvent.EventType.DEPOSIT_PAID],
        )
        events_by_type = {event.event_type: event for event in events}
        self.assertLessEqual(
            events_by_type[ProposalEvent.EventType.SIGNED].created_at,
            events_by_type[ProposalEvent.EventType.DEPOSIT_PAID].created_at,
        )

    def test_public_portal_rejects_tampered_expired_missing_and_wrong_method_requests(
        self,
    ) -> None:
        """Public portal endpoints return 401 on invalid/expired tokens, 404 on deleted proposals, and 405 on wrong methods."""
        proposal = self._create_sent_proposal()
        valid_token = make_public_token(proposal.id)
        tampered_token = f"{valid_token[:-2]}zz"

        for endpoint, method in (
            (f"/api/public/proposals/{tampered_token}/", "get"),
            (f"/api/public/proposals/{tampered_token}/sign/", "post"),
            (f"/api/public/proposals/{tampered_token}/pay-deposit/", "post"),
        ):
            res = getattr(self.client, method)(
                endpoint,
                data=json.dumps({"signerName": "Test"}) if method == "post" else None,
                content_type="application/json" if method == "post" else None,
            )
            self.assertEqual(res.status_code, 401)
            self.assertEqual(res.json()["code"], "invalid_token")

        # Expired token -> 401 token_expired
        with mock.patch("django.core.signing.time.time", return_value=1_700_000_000):
            old_token = make_public_token(proposal.id)
        with override_settings(PUBLIC_PORTAL_TOKEN_MAX_AGE=60):
            with mock.patch("django.core.signing.time.time", return_value=1_700_000_120):
                expired_res = self.client.get(f"/api/public/proposals/{old_token}/")
        self.assertEqual(expired_res.status_code, 401)
        self.assertEqual(expired_res.json()["code"], "expired_token")

        # Signed token pointing to deleted proposal -> 404
        ghost_token = make_public_token(uuid.uuid4())
        ghost_res = self.client.get(f"/api/public/proposals/{ghost_token}/")
        self.assertEqual(ghost_res.status_code, 404)
        self.assertEqual(ghost_res.json()["code"], "proposal_not_found")

        # Wrong HTTP methods -> 405
        self.assertEqual(
            self.client.post(
                f"/api/public/proposals/{valid_token}/",
                data="{}",
                content_type="application/json",
            ).status_code,
            405,
        )
        self.assertEqual(self.client.get(f"/api/public/proposals/{valid_token}/sign/").status_code, 405)
        self.assertEqual(
            self.client.get(f"/api/public/proposals/{valid_token}/pay-deposit/").status_code,
            405,
        )

        # OpenAPI schema documents all 3 public endpoints
        schema_paths = self.client.get("/api/schema/").json()["paths"]
        self.assertIn("/api/public/proposals/{token}/", schema_paths)
        self.assertIn("/api/public/proposals/{token}/sign/", schema_paths)
        self.assertIn("/api/public/proposals/{token}/pay-deposit/", schema_paths)


class FollowUpEngineAndEndpointTests(TestCase):
    def _create_proposal(self, *, status: str = Proposal.Status.SENT) -> Proposal:
        proposal = Proposal.objects.create(
            reference="CL-2026-880",
            title="AI Deal Copilot & Revenue Cockpit — Helix Cloud SAS",
            client_name="Claire Bernard",
            client_company="Helix Cloud SAS",
            client_email="claire@helixcloud.eu",
            currency=Proposal.Currency.EUR,
            status=status,
            executive_summary="Unified revenue analytics and AI deal copilot.",
            deliverables=[
                "Architecture & UX Design System",
                "Revenue Analytics Cockpit",
                "AI Deal Copilot & CRM Sync",
            ],
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            validity_days=14,
        )
        LineItem.objects.create(
            proposal=proposal,
            title="Platform Build",
            description="Full-stack delivery",
            quantity=Decimal("1.00"),
            unit_price=Decimal("10000.00"),
        )
        return proposal

    def test_follow_up_engine_generates_three_distinct_tones_in_fr_and_en(self) -> None:
        """POST /api/proposals/<id>/follow-up/ produces distinct consultative, executive, and urgent messages in FR and EN."""
        proposal = self._create_proposal(status=Proposal.Status.SENT)

        for lang, expected_currency_fragment in (("fr", "12 000,00 €"), ("en", "€12,000.00")):
            subjects = set()
            bodies = set()
            for tone in ("consultative", "executive", "urgent"):
                res = self.client.post(
                    f"/api/proposals/{proposal.id}/follow-up/",
                    data=json.dumps({"tone": tone, "lang": lang}),
                    content_type="application/json",
                )
                self.assertEqual(res.status_code, 200)
                data = res.json()
                self.assertEqual(data["tone"], tone)
                self.assertEqual(data["lang"], lang)
                self.assertEqual(data["engine"], "deterministic")
                self.assertIn(proposal.reference, data["subject"])
                self.assertIn("Helix Cloud SAS", data["subject"])
                self.assertIn(expected_currency_fragment, data["body"])
                self.assertIn("Claire", data["body"])
                self.assertTrue(data["call_to_action"])
                subjects.add(data["subject"])
                bodies.add(data["body"])

            self.assertEqual(len(subjects), 3, f"Expected 3 distinct subjects for lang={lang}")
            self.assertEqual(len(bodies), 3, f"Expected 3 distinct bodies for lang={lang}")

    def test_follow_up_endpoint_logs_audit_event_and_adapts_to_status(self) -> None:
        """Follow-up logs ProposalEvent.FOLLOW_UP, includes customContext/publicUrl, and adapts to SIGNED proposals."""
        proposal = self._create_proposal(status=Proposal.Status.SIGNED)

        res = self.client.post(
            f"/api/proposals/{proposal.id}/follow-up/",
            data=json.dumps(
                {
                    "tone": "executive",
                    "lang": "fr",
                    "customContext": "Créneau kickoff disponible jeudi 10h.",
                    "publicUrl": "https://app.closeai.example/portal?proposal=123",
                }
            ),
            content_type="application/json",
            REMOTE_ADDR="198.51.100.42",
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["proposal_id"], str(proposal.id))
        self.assertEqual(body["reference"], proposal.reference)
        self.assertEqual(body["status"], Proposal.Status.SIGNED)
        self.assertEqual(body["events_count"], 1)
        self.assertIn("Créneau kickoff disponible jeudi 10h.", body["body"])
        self.assertIn("https://app.closeai.example/portal?proposal=123", body["body"])
        self.assertIn("3 600,00 €", body["body"])

        event = ProposalEvent.objects.get(proposal=proposal)
        self.assertEqual(event.event_type, ProposalEvent.EventType.FOLLOW_UP)
        self.assertEqual(event.ip_address, "198.51.100.42")
        self.assertEqual(event.payload["tone"], "executive")
        self.assertEqual(event.payload["lang"], "fr")
        self.assertTrue(event.payload["has_custom_context"])
        self.assertEqual(event.payload["subject"], body["subject"])

    def test_follow_up_endpoint_validates_inputs_errors_and_openapi_schema(self) -> None:
        """Follow-up rejects invalid tone/lang/url/method with clean JSON errors and updates OpenAPI schema."""
        proposal = self._create_proposal(status=Proposal.Status.DRAFT)

        bad_tone = self.client.post(
            f"/api/proposals/{proposal.id}/follow-up/",
            data=json.dumps({"tone": "aggressive", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(bad_tone.status_code, 400)
        self.assertEqual(bad_tone.json()["code"], "validation_error")

        bad_lang = self.client.post(
            f"/api/proposals/{proposal.id}/follow-up/",
            data=json.dumps({"tone": "urgent", "lang": "es"}),
            content_type="application/json",
        )
        self.assertEqual(bad_lang.status_code, 400)
        self.assertEqual(bad_lang.json()["code"], "validation_error")

        bad_url = self.client.post(
            f"/api/proposals/{proposal.id}/follow-up/",
            data=json.dumps({"tone": "consultative", "lang": "en", "publicUrl": "javascript:alert(1)"}),
            content_type="application/json",
        )
        self.assertEqual(bad_url.status_code, 400)
        self.assertEqual(bad_url.json()["code"], "validation_error")

        missing_res = self.client.post(
            f"/api/proposals/{uuid.uuid4()}/follow-up/",
            data=json.dumps({"tone": "consultative", "lang": "en"}),
            content_type="application/json",
        )
        self.assertEqual(missing_res.status_code, 404)
        self.assertEqual(missing_res.json()["code"], "proposal_not_found")

        wrong_method = self.client.get(f"/api/proposals/{proposal.id}/follow-up/")
        self.assertEqual(wrong_method.status_code, 405)

        schema_paths = self.client.get("/api/schema/").json()["paths"]
        self.assertIn("/api/proposals/{id}/follow-up/", schema_paths)


class ProposalFilteringAndAnalyticsTests(TestCase):
    def _seed_dataset(self) -> list[Proposal]:
        p_draft = Proposal.objects.create(
            reference="CL-2026-701",
            title="AI Document Pipeline — Alpha Fin",
            client_name="Alice Martin",
            client_company="Alpha Fin SAS",
            client_email="alice@alphafin.eu",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.DRAFT,
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            view_count=0,
        )
        LineItem.objects.create(
            proposal=p_draft,
            title="Discovery",
            quantity=Decimal("2.00"),
            unit_price=Decimal("2500.00"),
        )  # subtotal=5000, tax=1000, total=6000, deposit=1800, weighted(0.15)=900

        p_sent = Proposal.objects.create(
            reference="CL-2026-702",
            title="Revenue Cockpit — Beta Corp",
            client_name="Bob Vance",
            client_company="Beta Corp",
            client_email="bob@betacorp.io",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.SENT,
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            view_count=4,
        )
        LineItem.objects.create(
            proposal=p_sent,
            title="Engineering",
            quantity=Decimal("1.00"),
            unit_price=Decimal("10000.00"),
        )  # subtotal=10000, tax=2000, total=12000, deposit=3600, weighted(0.45)=5400

        p_signed = Proposal.objects.create(
            reference="CL-2026-703",
            title="Compliance Portal — Gamma Labs",
            client_name="Clara Chen",
            client_company="Gamma Labs Inc.",
            client_email="clara@gammalabs.com",
            currency=Proposal.Currency.USD,
            status=Proposal.Status.SIGNED,
            tax_rate=Decimal("0.00"),
            deposit_percent=30,
            view_count=2,
        )
        LineItem.objects.create(
            proposal=p_signed,
            title="Portal Build",
            quantity=Decimal("1.00"),
            unit_price=Decimal("8000.00"),
        )  # subtotal=8000, tax=0, total=8000, deposit=2400, weighted(0.85)=6800

        p_paid = Proposal.objects.create(
            reference="CL-2026-704",
            title="Mobile Money Gateway — Delta Pay",
            client_name="David Kouassi",
            client_company="Delta Pay CM",
            client_email="david@deltapay.cm",
            currency=Proposal.Currency.XAF,
            status=Proposal.Status.DEPOSIT_PAID,
            tax_rate=Decimal("10.00"),
            deposit_percent=30,
            view_count=6,
        )
        LineItem.objects.create(
            proposal=p_paid,
            title="Core Integration",
            quantity=Decimal("1.00"),
            unit_price=Decimal("1000000.00"),
        )  # subtotal=1000000, tax=100000, total=1100000, deposit=330000, weighted(1.0)=1100000

        ProposalEvent.objects.create(
            proposal=p_sent,
            event_type=ProposalEvent.EventType.SENT,
            actor="studio",
        )
        ProposalEvent.objects.create(
            proposal=p_signed,
            event_type=ProposalEvent.EventType.SIGNED,
            actor="Clara Chen",
        )
        ProposalEvent.objects.create(
            proposal=p_paid,
            event_type=ProposalEvent.EventType.DEPOSIT_PAID,
            actor="client",
        )
        return [p_draft, p_sent, p_signed, p_paid]

    def test_proposal_list_filtering_by_status_currency_and_search_query(self) -> None:
        """GET /api/proposals/?status=&currency=&q= filters accurately and validates inputs."""
        self._seed_dataset()

        # Empty query params return full dataset cleanly
        res_all = self.client.get("/api/proposals/?status=&currency=&q=")
        self.assertEqual(res_all.status_code, 200)
        all_data = res_all.json()
        self.assertEqual(all_data["count"], 4)
        self.assertEqual(all_data["filters"], {"status": None, "currency": None, "q": None})

        # Single & multi-value status filter (case-insensitive)
        res_signed_paid = self.client.get("/api/proposals/?status=signed,deposit_paid")
        self.assertEqual(res_signed_paid.status_code, 200)
        self.assertEqual(
            {p["reference"] for p in res_signed_paid.json()["proposals"]},
            {"CL-2026-703", "CL-2026-704"},
        )

        # Currency filter
        res_eur = self.client.get("/api/proposals/?currency=eur")
        self.assertEqual(res_eur.status_code, 200)
        self.assertEqual(
            {p["reference"] for p in res_eur.json()["proposals"]},
            {"CL-2026-701", "CL-2026-702"},
        )

        # Search across reference, client_name, client_company, client_email, title
        for q_term, expected_ref in (
            ("CL-2026-703", "CL-2026-703"),
            ("bob@betacorp.io", "CL-2026-702"),
            ("Delta Pay CM", "CL-2026-704"),
            ("alice martin", "CL-2026-701"),
            ("Compliance Portal", "CL-2026-703"),
        ):
            res_q = self.client.get(f"/api/proposals/?q={q_term}")
            self.assertEqual(res_q.status_code, 200)
            self.assertEqual([p["reference"] for p in res_q.json()["proposals"]], [expected_ref])

        # Combined filter
        res_combo = self.client.get("/api/proposals/?status=SENT&currency=EUR&q=Beta")
        self.assertEqual(res_combo.status_code, 200)
        self.assertEqual(res_combo.json()["count"], 1)
        self.assertEqual(res_combo.json()["proposals"][0]["reference"], "CL-2026-702")

        # No matches returns 200 with empty list
        res_empty = self.client.get("/api/proposals/?q=NoSuchClientAnywhere")
        self.assertEqual(res_empty.status_code, 200)
        self.assertEqual(res_empty.json()["count"], 0)
        self.assertEqual(res_empty.json()["proposals"], [])

        # Invalid filters return 400 validation_error
        bad_status = self.client.get("/api/proposals/?status=CANCELLED")
        self.assertEqual(bad_status.status_code, 400)
        self.assertEqual(bad_status.json()["code"], "validation_error")

        bad_currency = self.client.get("/api/proposals/?currency=GBP")
        self.assertEqual(bad_currency.status_code, 400)
        self.assertEqual(bad_currency.json()["code"], "validation_error")

        too_long_q = self.client.get(f"/api/proposals/?q={'a' * 201}")
        self.assertEqual(too_long_q.status_code, 400)
        self.assertEqual(too_long_q.json()["code"], "validation_error")

    def test_proposal_analytics_endpoint_kpis_weighted_forecast_and_filters(self) -> None:
        """GET /api/proposals/analytics/ returns accurate ORM KPIs, funnel rates, and currency breakdowns."""
        self._seed_dataset()

        res = self.client.get("/api/proposals/analytics/")
        self.assertEqual(res.status_code, 200)
        body = res.json()

        summary = body["summary"]
        self.assertEqual(summary["total_proposals"], 4)
        self.assertEqual(summary["draft_count"], 1)
        self.assertEqual(summary["sent_count"], 1)
        self.assertEqual(summary["signed_count"], 1)
        self.assertEqual(summary["deposit_paid_count"], 1)
        self.assertEqual(summary["sent_or_beyond_count"], 3)
        self.assertEqual(summary["signed_or_beyond_count"], 2)
        self.assertEqual(summary["signature_rate_percent"], 66.67)
        self.assertEqual(summary["deposit_conversion_percent"], 50.0)
        self.assertEqual(summary["win_rate_percent"], 25.0)

        engagement = body["engagement"]
        self.assertEqual(engagement["total_views"], 12)
        self.assertEqual(engagement["viewed_proposals_count"], 3)
        self.assertEqual(engagement["avg_views_per_proposal"], 3.0)
        self.assertEqual(engagement["total_events"], 3)

        by_currency = body["by_currency"]
        self.assertEqual(by_currency["EUR"]["count"], 2)
        self.assertEqual(by_currency["EUR"]["gross_subtotal"], 15000.0)
        self.assertEqual(by_currency["EUR"]["gross_tax"], 3000.0)
        self.assertEqual(by_currency["EUR"]["gross_total"], 18000.0)
        self.assertEqual(by_currency["EUR"]["weighted_total"], 6300.0)
        self.assertEqual(by_currency["EUR"]["signed_or_paid_total"], 0.0)
        self.assertEqual(by_currency["EUR"]["deposit_expected_total"], 5400.0)
        self.assertEqual(by_currency["EUR"]["deposit_collected_total"], 0.0)

        self.assertEqual(by_currency["USD"]["gross_total"], 8000.0)
        self.assertEqual(by_currency["USD"]["weighted_total"], 6800.0)
        self.assertEqual(by_currency["USD"]["signed_or_paid_total"], 8000.0)
        self.assertEqual(by_currency["USD"]["deposit_collected_total"], 0.0)

        self.assertEqual(by_currency["XAF"]["gross_total"], 1100000.0)
        self.assertEqual(by_currency["XAF"]["weighted_total"], 1100000.0)
        self.assertEqual(by_currency["XAF"]["signed_or_paid_total"], 1100000.0)
        self.assertEqual(by_currency["XAF"]["deposit_collected_total"], 330000.0)

        by_status = {row["status"]: row for row in body["by_status"]}
        self.assertEqual(set(by_status.keys()), {"DRAFT", "SENT", "SIGNED", "DEPOSIT_PAID"})
        self.assertEqual(by_status["SENT"]["share_percent"], 25.0)
        self.assertEqual(by_status["SENT"]["currencies"]["EUR"]["weighted_total"], 5400.0)

        # Filtered analytics + empty-match analytics
        filtered = self.client.get("/api/proposals/analytics/?currency=EUR&status=SENT").json()
        self.assertEqual(filtered["summary"]["total_proposals"], 1)
        self.assertEqual(filtered["by_currency"]["EUR"]["gross_total"], 12000.0)
        self.assertEqual(filtered["engagement"]["total_events"], 1)

        empty = self.client.get("/api/proposals/analytics/?q=DoesNotExist").json()
        self.assertEqual(empty["summary"]["total_proposals"], 0)
        self.assertEqual(empty["summary"]["win_rate_percent"], 0.0)
        self.assertEqual(empty["by_currency"], {})
        self.assertEqual(len(empty["by_status"]), 4)

        # Invalid filter & wrong method & schema check
        self.assertEqual(self.client.get("/api/proposals/analytics/?status=INVALID").status_code, 400)
        self.assertEqual(self.client.post("/api/proposals/analytics/").status_code, 405)
        schema_paths = self.client.get("/api/schema/").json()["paths"]
        self.assertIn("/api/proposals/analytics/", schema_paths)

    def test_analytics_and_list_avoid_n_plus_one_queries(self) -> None:
        """Query count for get_proposal_analytics() and list_proposals() stays constant regardless of row count."""
        from proposals.services import get_proposal_analytics, list_proposals

        self._seed_dataset()
        with self.assertNumQueries(2):
            analytics_small = get_proposal_analytics(seed_if_empty=False)
        with self.assertNumQueries(3):
            listed_small = list_proposals(seed_if_empty=False)
        self.assertEqual(analytics_small["summary"]["total_proposals"], 4)
        self.assertEqual(len(listed_small), 4)

        # Add 8 more proposals with line items and events -> query count must remain identical
        for idx in range(8):
            p = Proposal.objects.create(
                reference=f"CL-2026-8{idx:02d}",
                title=f"Scale Deal {idx}",
                client_name=f"Client {idx}",
                currency=Proposal.Currency.EUR,
                status=Proposal.Status.SENT,
            )
            LineItem.objects.create(
                proposal=p,
                title="Sprint",
                quantity=Decimal("1.00"),
                unit_price=Decimal("3000.00"),
            )
            ProposalEvent.objects.create(
                proposal=p,
                event_type=ProposalEvent.EventType.CREATED,
                actor="studio",
            )

        with self.assertNumQueries(2):
            analytics_large = get_proposal_analytics(seed_if_empty=False)
        with self.assertNumQueries(3):
            listed_large = list_proposals(seed_if_empty=False)
        self.assertEqual(analytics_large["summary"]["total_proposals"], 12)
        self.assertEqual(len(listed_large), 12)


class ProposalCsvExportTests(TestCase):
    def _parse_csv_response(self, response):
        import csv
        import io

        raw_bytes = response.content
        self.assertTrue(raw_bytes.startswith(b"\xef\xbb\xbf"))
        decoded = raw_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))
        return list(reader), reader.fieldnames

    def test_csv_export_utf8_bom_headers_financial_math_and_constant_queries(self) -> None:
        """GET /api/proposals/export.csv returns UTF-8 BOM CSV with accurate accounting columns and no N+1."""
        p1 = Proposal.objects.create(
            reference="CL-2026-601",
            title="Refonte Systèmes & IA — Élan Conseil",
            client_name="Hélène Vasseur",
            client_company="Élan Conseil SAS",
            client_email="helene@elan.fr",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.SIGNED,
            tax_rate=Decimal("20.00"),
            deposit_percent=30,
            validity_days=21,
            signed_by_name="Hélène Vasseur",
            signature_hash="b" * 64,
            source_notes="SECRET MARGIN NOTE MUST NOT APPEAR",
            signed_ip="203.0.113.99",
            view_count=5,
        )
        LineItem.objects.create(
            proposal=p1,
            title="Architecture",
            quantity=Decimal("2.00"),
            unit_price=Decimal("3000.00"),
        )
        LineItem.objects.create(
            proposal=p1,
            title="QA",
            quantity=Decimal("1.00"),
            unit_price=Decimal("1500.00"),
        )

        p2 = Proposal.objects.create(
            reference="CL-2026-602",
            title="Cloud Ops — Apex",
            client_name="Marcus Cole",
            client_company="Apex Inc",
            currency=Proposal.Currency.USD,
            status=Proposal.Status.DRAFT,
            tax_rate=Decimal("0.00"),
            deposit_percent=30,
        )
        LineItem.objects.create(
            proposal=p2,
            title="Audit",
            quantity=Decimal("1.00"),
            unit_price=Decimal("4000.00"),
        )

        with self.assertNumQueries(3):
            res = self.client.get("/api/proposals/export.csv")

        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "text/csv; charset=utf-8")
        self.assertEqual(res["Cache-Control"], "no-store")
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        self.assertEqual(res["X-Export-Count"], "2")
        self.assertIn('attachment; filename="closeai-proposals-', res["Content-Disposition"])
        self.assertNotIn(b"SECRET MARGIN NOTE MUST NOT APPEAR", res.content)
        self.assertNotIn(b"203.0.113.99", res.content)

        rows, fieldnames = self._parse_csv_response(res)
        self.assertEqual(len(rows), 2)
        self.assertIn("total_amount", fieldnames)
        self.assertNotIn("source_notes", fieldnames)
        self.assertNotIn("signed_ip", fieldnames)

        by_ref = {row["reference"]: row for row in rows}
        row1 = by_ref["CL-2026-601"]
        self.assertEqual(row1["title"], "Refonte Systèmes & IA — Élan Conseil")
        self.assertEqual(row1["line_items_count"], "2")
        self.assertEqual(row1["subtotal"], "7500.00")
        self.assertEqual(row1["tax_rate_percent"], "20.00")
        self.assertEqual(row1["tax_amount"], "1500.00")
        self.assertEqual(row1["total_amount"], "9000.00")
        self.assertEqual(row1["deposit_percent"], "30")
        self.assertEqual(row1["deposit_amount"], "2700.00")
        self.assertEqual(row1["signed_by_name"], "Hélène Vasseur")
        self.assertEqual(row1["signature_hash"], "b" * 64)
        self.assertEqual(row1["view_count"], "5")

    def test_csv_export_neutralizes_formula_injection_payloads(self) -> None:
        """CSV cells starting with =, +, -, @, tab, CR, or padded formulas are prefixed with a single quote."""
        from proposals.exporters import sanitize_csv_cell

        payloads = [
            "=CMD|' /C calc'!A0",
            "+SUM(1,1)",
            "-2+3+cmd|' /C calc'!A0",
            "@IMPORTXML(\"http://evil.example\",\"//a\")",
            "\t=1+1",
            "\r=2+2",
            "\n=3+3",
            "  =HYPERLINK(\"http://evil.example\",\"click\")",
        ]
        for dangerous in payloads:
            escaped = sanitize_csv_cell(dangerous)
            self.assertEqual(escaped, f"'{dangerous}")

        self.assertEqual(sanitize_csv_cell("Normal Corp"), "Normal Corp")
        self.assertEqual(sanitize_csv_cell(""), "")
        self.assertEqual(sanitize_csv_cell(None), "")

        p = Proposal.objects.create(
            reference="CL-2026-610",
            title="=HYPERLINK(\"http://evil.test\",\"Click\")",
            client_name="+cmd|' /C calc'!A0",
            client_company="  -1+1",
            signed_by_name="@SUM(A1:A2)",
        )
        LineItem.objects.create(
            proposal=p,
            title="Item",
            quantity=Decimal("1.00"),
            unit_price=Decimal("1000.00"),
        )

        res = self.client.get("/api/proposals/export.csv")
        self.assertEqual(res.status_code, 200)
        rows, _ = self._parse_csv_response(res)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "'=HYPERLINK(\"http://evil.test\",\"Click\")")
        self.assertEqual(rows[0]["client_name"], "'+cmd|' /C calc'!A0")
        self.assertEqual(rows[0]["client_company"], "'  -1+1")
        self.assertEqual(rows[0]["signed_by_name"], "'@SUM(A1:A2)")

    def test_csv_export_supports_filters_validation_errors_and_openapi_schema(self) -> None:
        """CSV export respects ?status=&currency=&q=, rejects invalid filters (400), and updates /api/schema/."""
        Proposal.objects.create(
            reference="CL-2026-620",
            title="EUR Sent Deal",
            client_name="Alice",
            currency=Proposal.Currency.EUR,
            status=Proposal.Status.SENT,
        )
        Proposal.objects.create(
            reference="CL-2026-621",
            title="USD Signed Deal",
            client_name="Bob",
            currency=Proposal.Currency.USD,
            status=Proposal.Status.SIGNED,
        )

        filtered = self.client.get("/api/proposals/export.csv?status=SIGNED&currency=USD&q=Bob")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered["X-Export-Count"], "1")
        self.assertIn("closeai-proposals-usd-signed-", filtered["Content-Disposition"])
        rows, _ = self._parse_csv_response(filtered)
        self.assertEqual([r["reference"] for r in rows], ["CL-2026-621"])

        empty = self.client.get("/api/proposals/export.csv?q=NoMatchHere")
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty["X-Export-Count"], "0")
        empty_rows, empty_fields = self._parse_csv_response(empty)
        self.assertEqual(empty_rows, [])
        self.assertIn("reference", empty_fields)

        bad_filter = self.client.get("/api/proposals/export.csv?status=INVALID")
        self.assertEqual(bad_filter.status_code, 400)
        self.assertEqual(bad_filter.json()["code"], "validation_error")

        wrong_method = self.client.post("/api/proposals/export.csv")
        self.assertEqual(wrong_method.status_code, 405)

        schema_paths = self.client.get("/api/schema/").json()["paths"]
        self.assertIn("/api/proposals/export.csv", schema_paths)


class MiddlewareHardeningTests(TestCase):
    def setUp(self) -> None:
        super().setUp()
        caches["default"].clear()

    def tearDown(self) -> None:
        caches["default"].clear()
        super().tearDown()

    def test_security_headers_and_request_id_propagation_and_sanitization(self) -> None:
        """SecurityHeadersMiddleware attaches strict security headers and validates/propagates X-Request-ID."""
        res_generated = self.client.get("/api/health/")
        self.assertEqual(res_generated.status_code, 200)
        generated_id = res_generated["X-Request-ID"]
        uuid.UUID(generated_id)
        self.assertEqual(res_generated["X-Content-Type-Options"], "nosniff")
        self.assertEqual(res_generated["Referrer-Policy"], "strict-origin-when-cross-origin")
        self.assertEqual(res_generated["X-Frame-Options"], "DENY")
        self.assertEqual(
            res_generated["Permissions-Policy"],
            "camera=(), microphone=(), geolocation=()",
        )
        self.assertEqual(res_generated["Cross-Origin-Opener-Policy"], "same-origin")
        self.assertEqual(res_generated["Cross-Origin-Resource-Policy"], "cross-origin")
        self.assertEqual(res_generated["Cache-Control"], "no-store")
        self.assertEqual(res_generated["Pragma"], "no-cache")

        # Valid incoming X-Request-ID is echoed verbatim
        res_echo = self.client.get("/api/health/", HTTP_X_REQUEST_ID="req-closeai_2026.01")
        self.assertEqual(res_echo.status_code, 200)
        self.assertEqual(res_echo["X-Request-ID"], "req-closeai_2026.01")

        # Unsafe or oversized X-Request-ID is replaced with a fresh UUID4
        for unsafe_id in ("bad\r\nheader", "space not allowed", "x" * 65):
            res_sanitized = self.client.get("/api/health/", HTTP_X_REQUEST_ID=unsafe_id)
            self.assertNotEqual(res_sanitized["X-Request-ID"], unsafe_id)
            uuid.UUID(res_sanitized["X-Request-ID"])

    def test_sliding_window_rate_limit_enforces_429_retry_after_and_window_recovery(self) -> None:
        """SlidingWindowRateLimitMiddleware returns 429 + Retry-After on burst, isolates IPs, and recovers after window."""
        with override_settings(
            RATE_LIMIT_ENABLED=True,
            RATE_LIMIT_REQUESTS=2,
            RATE_LIMIT_WINDOW_SECONDS=30,
            RATE_LIMIT_EXEMPT_PATHS=["/api/health/"],
        ):
            with mock.patch("closeai_backend.middleware.time.time", return_value=1_700_000_000.0):
                r1 = self.client.get("/api/schema/", HTTP_X_FORWARDED_FOR="198.51.100.10")
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1["X-RateLimit-Limit"], "2")
                self.assertEqual(r1["X-RateLimit-Remaining"], "1")
                self.assertEqual(r1["X-RateLimit-Reset"], "1700000030")

            with mock.patch("closeai_backend.middleware.time.time", return_value=1_700_000_005.0):
                r2 = self.client.get("/api/schema/", HTTP_X_FORWARDED_FOR="198.51.100.10")
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r2["X-RateLimit-Remaining"], "0")

            # 3rd request within 30s window triggers 429 with security & CORS headers intact
            with mock.patch("closeai_backend.middleware.time.time", return_value=1_700_000_010.0):
                r3 = self.client.get(
                    "/api/schema/",
                    HTTP_X_FORWARDED_FOR="198.51.100.10",
                    HTTP_X_REQUEST_ID="burst-trace-1",
                )
                self.assertEqual(r3.status_code, 429)
                self.assertEqual(r3["Retry-After"], "20")
                self.assertEqual(r3["X-RateLimit-Limit"], "2")
                self.assertEqual(r3["X-RateLimit-Remaining"], "0")
                self.assertEqual(r3["X-RateLimit-Reset"], "1700000030")
                self.assertEqual(r3["X-Request-ID"], "burst-trace-1")
                self.assertEqual(r3["X-Content-Type-Options"], "nosniff")
                self.assertEqual(r3["Cache-Control"], "no-store")
                body = r3.json()
                self.assertEqual(body["code"], "rate_limit_exceeded")
                self.assertEqual(body["status"], 429)
                self.assertEqual(body["details"]["retry_after"], 20)

                # Exempt path and OPTIONS preflight remain allowed even when IP is saturated
                exempt_res = self.client.get("/api/health/", HTTP_X_FORWARDED_FOR="198.51.100.10")
                self.assertEqual(exempt_res.status_code, 200)
                options_res = self.client.options("/api/schema/", HTTP_X_FORWARDED_FOR="198.51.100.10")
                self.assertEqual(options_res.status_code, 200)

                # Different client IP has an independent sliding window
                other_ip_res = self.client.get("/api/schema/", HTTP_X_FORWARDED_FOR="198.51.100.11")
                self.assertEqual(other_ip_res.status_code, 200)
                self.assertEqual(other_ip_res["X-RateLimit-Remaining"], "1")

            # After the first request ages out past 30s (at t + 31s), slot slides open again
            with mock.patch("closeai_backend.middleware.time.time", return_value=1_700_000_031.0):
                recovered = self.client.get("/api/schema/", HTTP_X_FORWARDED_FOR="198.51.100.10")
                self.assertEqual(recovered.status_code, 200)
                self.assertEqual(recovered["X-RateLimit-Remaining"], "0")
                self.assertEqual(recovered["X-RateLimit-Reset"], "1700000035")

    def test_rate_limit_disable_flag_and_cors_production_policy(self) -> None:
        """RATE_LIMIT_ENABLED=False bypasses throttling and SimpleCorsMiddleware enforces CORS_ALLOW_ALL_ORIGINS=False."""
        with override_settings(
            RATE_LIMIT_ENABLED=False,
            RATE_LIMIT_REQUESTS=1,
            CORS_ALLOWED_ORIGINS=["https://app.closeai.io"],
            CORS_ALLOW_ALL_ORIGINS=False,
        ):
            r_allowed = self.client.get("/api/schema/", HTTP_ORIGIN="https://app.closeai.io")
            self.assertEqual(r_allowed.status_code, 200)
            self.assertEqual(r_allowed["Access-Control-Allow-Origin"], "https://app.closeai.io")
            self.assertEqual(r_allowed["Vary"], "Origin")
            self.assertIn("X-Request-ID", r_allowed["Access-Control-Expose-Headers"])
            self.assertIn("Retry-After", r_allowed["Access-Control-Expose-Headers"])

            r_blocked_origin = self.client.get("/api/schema/", HTTP_ORIGIN="https://evil.example")
            self.assertEqual(r_blocked_origin.status_code, 200)
            self.assertNotIn("Access-Control-Allow-Origin", r_blocked_origin)
            self.assertEqual(r_blocked_origin["Vary"], "Origin")
            self.assertNotIn("X-RateLimit-Limit", r_blocked_origin)


class OpenApiAndDocsTests(TestCase):
    def setUp(self) -> None:
        super().setUp()
        caches["default"].clear()

    def tearDown(self) -> None:
        caches["default"].clear()
        super().tearDown()

    def _collect_refs(self, node) -> list[str]:
        refs: list[str] = []
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "$ref" and isinstance(value, str):
                    refs.append(value)
                else:
                    refs.extend(self._collect_refs(value))
        elif isinstance(node, list):
            for item in node:
                refs.extend(self._collect_refs(item))
        return refs

    def test_openapi_31_schema_covers_all_paths_components_and_valid_refs(self) -> None:
        """GET /api/schema/ returns a complete OpenAPI 3.1.0 spec with valid $ref targets."""
        res = self.client.get("/api/schema/")
        self.assertEqual(res.status_code, 200)
        spec = res.json()

        self.assertEqual(spec["openapi"], "3.1.0")
        self.assertEqual(spec["jsonSchemaDialect"], "https://spec.openapis.org/oas/3.1/dialect/base")
        self.assertEqual(spec["info"]["title"], "CloseAI Proposals REST API")
        self.assertEqual([t["name"] for t in spec["tags"]], ["System", "Proposals", "Public Portal"])

        expected_paths = {
            "/api/health/",
            "/api/schema/",
            "/api/docs/",
            "/api/proposals/",
            "/api/proposals/analytics/",
            "/api/proposals/export.csv",
            "/api/proposals/generate/",
            "/api/proposals/{id}/",
            "/api/proposals/{id}/duplicate/",
            "/api/proposals/{id}/events/",
            "/api/proposals/{id}/follow-up/",
            "/api/proposals/{id}/send/",
            "/api/proposals/{id}/sign/",
            "/api/proposals/{id}/pay-deposit/",
            "/api/public/proposals/{token}/",
            "/api/public/proposals/{token}/sign/",
            "/api/public/proposals/{token}/pay-deposit/",
        }
        self.assertEqual(set(spec["paths"].keys()), expected_paths)

        schemas = spec["components"]["schemas"]
        responses = spec["components"]["responses"]
        for schema_name in (
            "ErrorEnvelope",
            "Proposal",
            "PublicProposal",
            "ProposalListResponse",
            "ProposalAnalyticsResponse",
            "ProposalEventsResponse",
            "GenerateProposalRequest",
            "PatchProposalRequest",
            "SignProposalRequest",
            "FollowUpRequest",
            "FollowUpResponse",
        ):
            self.assertIn(schema_name, schemas)
        self.assertEqual(schemas["Proposal"]["properties"]["signed_at"]["type"], ["string", "null"])
        self.assertNotIn("source_notes", schemas["PublicProposal"]["properties"])
        self.assertIn("source_notes", schemas["Proposal"]["properties"])

        for ref in self._collect_refs(spec):
            if ref.startswith("#/components/schemas/"):
                target = ref.removeprefix("#/components/schemas/")
                self.assertIn(target, schemas, msg=f"Dangling schema $ref: {ref}")
            elif ref.startswith("#/components/responses/"):
                target = ref.removeprefix("#/components/responses/")
                self.assertIn(target, responses, msg=f"Dangling response $ref: {ref}")
            else:
                self.fail(f"Unexpected $ref format: {ref}")

    def test_swagger_ui_docs_endpoint_renders_html_and_escapes_schema_url(self) -> None:
        """GET /api/docs/ serves Swagger UI HTML backed by /api/schema/ and escapes custom URLs safely."""
        from proposals.openapi import build_swagger_ui_html

        res = self.client.get("/api/docs/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        html_body = res.content.decode("utf-8")
        self.assertIn("<!DOCTYPE html>", html_body)
        self.assertIn("SwaggerUIBundle", html_body)
        self.assertIn('"/api/schema/"', html_body)
        self.assertIn("OpenAPI 3.1.0", html_body)

        self.assertEqual(self.client.post("/api/docs/").status_code, 405)

        escaped_html = build_swagger_ui_html(schema_url='"/api/schema/?x=<script>"')
        self.assertNotIn('href=""/api/schema/?x=<script>""', escaped_html)
        self.assertIn("&lt;script&gt;", escaped_html)


class DevOpsAndHardeningTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent

    def test_health_check_verifies_database_and_reports_degraded_503_on_failure(self) -> None:
        """GET /api/health/ verifies DB readiness (200 ok) and returns 503 degraded when DB is down."""
        res = self.client.get("/api/health/")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], "closeai-backend")
        self.assertEqual(body["database"], "ok")
        self.assertIn("timestamp", body)
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        self.assertEqual(res["Cache-Control"], "no-store")
        self.assertEqual(self.client.post("/api/health/").status_code, 405)

        with mock.patch(
            "proposals.views.connection.ensure_connection",
            side_effect=OperationalError("database offline"),
        ):
            degraded = self.client.get("/api/health/")
        self.assertEqual(degraded.status_code, 503)
        degraded_body = degraded.json()
        self.assertEqual(degraded_body["status"], "degraded")
        self.assertEqual(degraded_body["database"], "unavailable")

    def test_ci_workflow_covers_django_qa_angular_build_and_compose(self) -> None:
        """CI workflow enforces least-privilege permissions, Django QA, Angular build, and Compose validation."""
        ci_path = self.REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_path.is_file(), msg=f"Missing CI workflow at {ci_path}")
        content = ci_path.read_text(encoding="utf-8")

        for expected_snippet in (
            "contents: read",
            "branches: [main]",
            "python manage.py check",
            "python manage.py makemigrations --check --dry-run",
            "python manage.py test -v 2",
            "npx tsc --noEmit -p tsconfig.app.json",
            "npx ng build --configuration production",
            "docker compose -f docker-compose.yml config --quiet",
        ):
            self.assertIn(expected_snippet, content)

    def test_docker_compose_defines_healthchecks_and_service_healthy_dependency(self) -> None:
        """docker-compose.yml configures backend/frontend healthchecks and service_healthy dependency."""
        compose_path = self.REPO_ROOT / "docker-compose.yml"
        self.assertTrue(compose_path.is_file(), msg=f"Missing docker-compose.yml at {compose_path}")
        content = compose_path.read_text(encoding="utf-8")

        self.assertEqual(content.count("healthcheck:"), 2)
        for expected_snippet in (
            "http://127.0.0.1:8000/api/health/",
            "http://127.0.0.1:4200/",
            "condition: service_healthy",
            "start_period:",
            "retries:",
        ):
            self.assertIn(expected_snippet, content)


class AngularApiContractSyncTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent
    FRONTEND_APP = REPO_ROOT / "frontend" / "src" / "app"

    def setUp(self) -> None:
        super().setUp()
        caches["default"].clear()

    def tearDown(self) -> None:
        caches["default"].clear()
        super().tearDown()

    def test_angular_api_service_and_model_align_with_django_contract(self) -> None:
        """Angular model & ProposalApiService match Django's endpoints, notes, DEPOSIT_PAID->paid, and patchProposal."""
        model_path = self.FRONTEND_APP / "models" / "proposal.model.ts"
        api_path = self.FRONTEND_APP / "core" / "api" / "proposal-api.service.ts"
        svc_path = self.FRONTEND_APP / "services" / "proposal.service.ts"

        for path in (model_path, api_path, svc_path):
            self.assertTrue(path.is_file(), msg=f"Missing Angular contract file: {path}")

        model_src = model_path.read_text(encoding="utf-8")
        api_src = api_path.read_text(encoding="utf-8")
        svc_src = svc_path.read_text(encoding="utf-8")

        self.assertIn("export function mapBackendStatusToDealStatus", model_src)
        self.assertIn("'DEPOSIT_PAID'", model_src)
        self.assertIn("export function toApiCurrency", model_src)
        self.assertIn("export interface PatchProposalPayload", model_src)
        self.assertIn("export function normalizeProposal", model_src)

        for method_sig in (
            "listProposals(",
            "generateProposal(",
            "patchProposal(",
            "duplicateProposal(",
            "sendProposal(",
            "signProposal(",
            "payDeposit(",
            "getProposalEvents(",
            "generateFollowUp(",
            "getAnalytics(",
            "exportCsv(",
            "getPublicProposal(",
            "signPublicProposal(",
            "payPublicProposalDeposit(",
        ):
            self.assertIn(method_sig, api_src)

        self.assertIn("notes,", api_src)
        self.assertIn("signerName", api_src)
        self.assertNotIn("/status/", api_src)
        self.assertNotIn("/status/", svc_src)
        self.assertIn("private readonly api = inject(ProposalApiService)", svc_src)
        self.assertIn("async patchProposal(", svc_src)

    def test_angular_payload_shapes_roundtrip_through_django_lifecycle(self) -> None:
        """Exact payloads produced by ProposalApiService succeed across generate -> patch -> send -> sign -> pay-deposit."""
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": ""}, clear=False):
            gen_res = self.client.post(
                "/api/proposals/generate/",
                data=json.dumps(
                    {
                        "notes": (
                            "Atelier découverte avec Nadia (CEO, SahelPay). "
                            "Budget 12000000 FCFA, livraison 6 semaines, intégration Mobile Money."
                        ),
                        "client_name": "Nadia Kouassi",
                        "client_company": "SahelPay",
                        "client_email": "nadia@sahelpay.cm",
                        "currency": "XAF",
                        "lang": "fr",
                    }
                ),
                content_type="application/json",
            )
        self.assertEqual(gen_res.status_code, 201)
        created = gen_res.json()
        self.assertEqual(created["currency"], "XAF")
        self.assertEqual(created["status"], "DRAFT")
        proposal_id = created["id"]

        patch_res = self.client.patch(
            f"/api/proposals/{proposal_id}/",
            data=json.dumps(
                {
                    "expected_version": created["version"],
                    "notes": "Notes mises à jour depuis le studio Angular.",
                    "line_items": [
                        {
                            "title": "Architecture & Core API",
                            "description": "Django 5 + Angular 19",
                            "quantity": 10,
                            "unit_price": 450000,
                        }
                    ],
                    "milestones": [
                        {"title": "Acompte (30%)", "due_offset": "Signature", "percentage": 30},
                        {"title": "Beta (40%)", "due_offset": "Semaine 4", "percentage": 40},
                        {"title": "Solde (30%)", "due_offset": "Mise en prod", "percentage": 30},
                    ],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(patch_res.status_code, 200)
        patched = patch_res.json()
        self.assertEqual(patched["version"], created["version"] + 1)
        self.assertEqual(patched["source_notes"], "Notes mises à jour depuis le studio Angular.")
        self.assertEqual(len(patched["line_items"]), 1)

        send_res = self.client.post(f"/api/proposals/{proposal_id}/send/", data="{}", content_type="application/json")
        self.assertEqual(send_res.status_code, 200)
        self.assertEqual(send_res.json()["status"], "SENT")

        sign_res = self.client.post(
            f"/api/proposals/{proposal_id}/sign/",
            data=json.dumps({"signerName": "Nadia Kouassi"}),
            content_type="application/json",
        )
        self.assertEqual(sign_res.status_code, 200)
        self.assertEqual(sign_res.json()["status"], "SIGNED")
        self.assertEqual(sign_res.json()["signed_by_name"], "Nadia Kouassi")

        pay_res = self.client.post(
            f"/api/proposals/{proposal_id}/pay-deposit/",
            data="{}",
            content_type="application/json",
        )
        self.assertEqual(pay_res.status_code, 200)
        paid = pay_res.json()
        self.assertEqual(paid["status"], "DEPOSIT_PAID")
        self.assertIsNotNone(paid["deposit_paid_at"])


class ToastAccessibilityAndStoreTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent
    FRONTEND_APP = REPO_ROOT / "frontend" / "src" / "app"

    def test_toast_store_and_accessible_container_contract(self) -> None:
        """ToastStore and ToastContainerComponent enforce ARIA live status, Undo action, reduced motion, and zero hardcoded hex."""
        model_path = self.FRONTEND_APP / "core" / "store" / "toast.model.ts"
        store_path = self.FRONTEND_APP / "core" / "store" / "toast.store.ts"
        container_path = self.FRONTEND_APP / "shared" / "toast-container.component.ts"
        app_path = self.FRONTEND_APP / "app.component.ts"

        for path in (model_path, store_path, container_path, app_path):
            self.assertTrue(path.is_file(), msg=f"Missing Angular toast file: {path}")

        store_src = store_path.read_text(encoding="utf-8")
        container_src = container_path.read_text(encoding="utf-8")
        app_src = app_path.read_text(encoding="utf-8")

        for method_sig in (
            "show(",
            "success(",
            "info(",
            "warning(",
            "error(",
            "undo(",
            "pauseTimer(",
            "resumeTimer(",
            "triggerAction(",
            "dismiss(",
            "clear(",
        ):
            self.assertIn(method_sig, store_src)

        for a11y_marker in (
            'role="status"',
            'aria-live="polite"',
            'aria-atomic="true"',
            "prefers-reduced-motion",
            ":focus-visible",
            "no-print",
            "toastStore.pauseTimer(",
            "toastStore.resumeTimer(",
            "onActionClick(",
            "toastStore.dismiss(",
        ):
            self.assertIn(a11y_marker, container_src)

        # Enforce zero hardcoded hex colors in the new ToastContainerComponent
        self.assertIsNone(
            re.search(r"#[0-9a-fA-F]{3,8}\b", container_src),
            msg="ToastContainerComponent must use CSS tokens instead of hardcoded hex colors.",
        )

        # Verify AppComponent mounts ToastContainerComponent and injects ToastStore
        self.assertIn("ToastContainerComponent", app_src)
        self.assertIn("<app-toast-container", app_src)
        self.assertIn("inject(ToastStore)", app_src)


class ProposalStoreOptimisticUiTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent
    FRONTEND_APP = REPO_ROOT / "frontend" / "src" / "app"

    def test_proposal_store_signals_debounced_patch_saving_saved_and_rollback(self) -> None:
        """ProposalStore implements reactive Signals, saving/saved state, debounced PATCH, rollback, and cleanup."""
        state_path = self.FRONTEND_APP / "core" / "store" / "proposal-store.state.ts"
        seed_path = self.FRONTEND_APP / "core" / "store" / "proposal-seed.data.ts"
        store_path = self.FRONTEND_APP / "core" / "store" / "proposal.store.ts"
        svc_path = self.FRONTEND_APP / "services" / "proposal.service.ts"
        app_path = self.FRONTEND_APP / "app.component.ts"

        for path in (state_path, seed_path, store_path, svc_path, app_path):
            self.assertTrue(path.is_file(), msg=f"Missing ProposalStore file: {path}")

        state_src = state_path.read_text(encoding="utf-8")
        store_src = store_path.read_text(encoding="utf-8")
        svc_src = svc_path.read_text(encoding="utf-8")
        app_src = app_path.read_text(encoding="utf-8")

        for helper_sym in (
            "SaveState",
            "DEFAULT_PATCH_DEBOUNCE_MS",
            "mergePatchPayloads",
            "applyOptimisticPatchToProposal",
            "applyOptimisticStatusToProposal",
            "applyOptimisticSignToProposal",
            "applyOptimisticPayDepositToProposal",
            "rollbackProposalItem",
        ):
            self.assertIn(helper_sym, state_src)

        for store_marker in (
            "implements OnDestroy",
            "saveState = this._saveState.asReadonly()",
            "saving = this._saving.asReadonly()",
            "isSaving = computed(",
            "isSaved = computed(",
            "selectedProposal = computed<Proposal | null>(",
            "queuePatch(",
            "flushPatch(",
            "runOptimisticMutation(",
            "rollbackProposalItem(",
            "ngOnDestroy(",
        ):
            self.assertIn(store_marker, store_src)

        self.assertIn("inject(ProposalStore)", svc_src)
        self.assertIn("saveState = this.store.saveState", svc_src)
        self.assertIn("queuePatch(", svc_src)
        self.assertIn("flushPatch(", svc_src)

        self.assertIn("proposalService.saveState()", app_src)
        self.assertIn("save-indicator", app_src)
        self.assertIn("saveStateLabel()", app_src)
        self.assertIn("prefers-reduced-motion", app_src)


class DesignSystemModularityAndA11yTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent
    FRONTEND_SRC = REPO_ROOT / "frontend" / "src"
    STYLES_DIR = FRONTEND_SRC / "styles"

    @staticmethod
    def _relative_luminance(hex_color: str) -> float:
        hex_value = hex_color.lstrip("#")
        channels = [int(hex_value[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
        linear = [
            c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            for c in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    @classmethod
    def _contrast_ratio(cls, fg_hex: str, bg_hex: str) -> float:
        l1 = cls._relative_luminance(fg_hex)
        l2 = cls._relative_luminance(bg_hex)
        lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
        return (lighter + 0.05) / (darker + 0.05)

    def test_styles_entry_imports_modular_partials_and_enforces_zero_hex_outside_tokens(self) -> None:
        """styles.css imports _tokens.css, _components.css, and _print.css; zero hardcoded hex outside _tokens.css."""
        entry_path = self.FRONTEND_SRC / "styles.css"
        tokens_path = self.STYLES_DIR / "_tokens.css"
        components_path = self.STYLES_DIR / "_components.css"
        print_path = self.STYLES_DIR / "_print.css"

        for path in (entry_path, tokens_path, components_path, print_path):
            self.assertTrue(path.is_file(), msg=f"Missing stylesheet file: {path}")

        entry_src = entry_path.read_text(encoding="utf-8")
        tokens_pos = entry_src.find("@import './styles/_tokens.css';")
        components_pos = entry_src.find("@import './styles/_components.css';")
        print_pos = entry_src.find("@import './styles/_print.css';")
        self.assertGreaterEqual(tokens_pos, 0)
        self.assertGreater(components_pos, tokens_pos)
        self.assertGreater(print_pos, components_pos)

        hex_pattern = re.compile(r"#[0-9a-fA-F]{3,8}\b")
        for css_path in (entry_path, components_path, print_path):
            self.assertIsNone(
                hex_pattern.search(css_path.read_text(encoding="utf-8")),
                msg=f"Hardcoded hex literal found in {css_path.name}; move to _tokens.css.",
            )

        for ts_path in (self.FRONTEND_SRC / "app").rglob("*.ts"):
            self.assertIsNone(
                hex_pattern.search(ts_path.read_text(encoding="utf-8")),
                msg=f"Hardcoded hex literal found in {ts_path.relative_to(self.REPO_ROOT)}.",
            )

    def test_tokens_wcag_aa_contrast_and_motion_budget(self) -> None:
        """All ink/background pairs in _tokens.css meet WCAG 2.1 AA >= 4.5:1 and motion tokens are < 220ms."""
        tokens_src = (self.STYLES_DIR / "_tokens.css").read_text(encoding="utf-8")
        tokens = dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", tokens_src))

        for required_token in (
            "--bg-canvas",
            "--bg-surface",
            "--bg-subtle",
            "--ink-primary",
            "--ink-secondary",
            "--ink-muted",
            "--ink-on-accent",
            "--accent-indigo",
            "--accent-emerald",
            "--accent-amber",
            "--accent-rose",
            "--motion-fast",
            "--motion-base",
            "--motion-slow",
        ):
            self.assertIn(required_token, tokens)

        contrast_pairs = [
            ("--ink-primary", "--bg-canvas"),
            ("--ink-primary", "--bg-surface"),
            ("--ink-primary", "--bg-subtle"),
            ("--ink-secondary", "--bg-canvas"),
            ("--ink-secondary", "--bg-surface"),
            ("--ink-secondary", "--bg-subtle"),
            ("--ink-muted", "--bg-canvas"),
            ("--ink-muted", "--bg-surface"),
            ("--ink-muted", "--bg-subtle"),
            ("--ink-on-accent", "--accent-indigo"),
            ("--ink-on-accent", "--accent-emerald"),
            ("--accent-indigo", "--accent-indigo-soft"),
            ("--accent-emerald", "--accent-emerald-soft"),
            ("--accent-amber", "--accent-amber-soft"),
            ("--accent-rose", "--accent-rose-soft"),
        ]
        for fg_token, bg_token in contrast_pairs:
            ratio = self._contrast_ratio(tokens[fg_token], tokens[bg_token])
            self.assertGreaterEqual(
                ratio,
                4.5,
                msg=f"WCAG 2.1 AA contrast failure for {fg_token} on {bg_token}: {ratio:.2f}:1",
            )

        for motion_token in ("--motion-fast", "--motion-base", "--motion-slow"):
            ms_match = re.fullmatch(r"(\d+)ms", tokens[motion_token].strip())
            self.assertIsNotNone(ms_match, msg=f"Invalid ms duration for {motion_token}")
            self.assertLess(int(ms_match.group(1)), 220)

    def test_components_and_print_partials_enforce_a11y_skeletons_and_a4_pdf(self) -> None:
        """_components.css, _print.css, and pipeline rows enforce :focus-visible, reduced motion, Enter+Space, and A4 print."""
        components_src = (self.STYLES_DIR / "_components.css").read_text(encoding="utf-8")
        print_src = (self.STYLES_DIR / "_print.css").read_text(encoding="utf-8")
        pipeline_src = (self.FRONTEND_SRC / "app" / "components" / "pipeline-board.component.ts").read_text(
            encoding="utf-8"
        )

        for marker in (
            "button:focus-visible",
            '[role="button"]:focus-visible',
            ".tabular-nums",
            ".sr-only",
            ".skeleton",
            "@media (prefers-reduced-motion: reduce)",
        ):
            self.assertIn(marker, components_src)

        for print_marker in (
            "@media print",
            "size: A4",
            "margin: 14mm 16mm",
            "break-inside: avoid",
            ".no-print",
            ".proposal-document",
        ):
            self.assertIn(print_marker, print_src)

        self.assertIn("(keydown.enter)", pipeline_src)
        self.assertIn("(keydown.space)", pipeline_src)
        self.assertIn('[attr.aria-selected]="selectedStatus() === filter"', pipeline_src)


class UrlDeepLinkingAndPersistenceTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent
    FRONTEND_APP = REPO_ROOT / "frontend" / "src" / "app"

    def test_url_deep_linking_and_ui_state_persistence_contract(self) -> None:
        """AppComponent, ProposalPortalComponent, and ProposalStore implement ?proposal=&mode=client deep-linking, popstate, and localStorage persistence."""
        url_state_path = self.FRONTEND_APP / "core" / "navigation" / "url-state.ts"
        url_state_spec_path = self.FRONTEND_APP / "core" / "navigation" / "url-state.spec.ts"
        app_path = self.FRONTEND_APP / "app.component.ts"
        portal_path = self.FRONTEND_APP / "components" / "proposal-portal.component.ts"
        store_path = self.FRONTEND_APP / "core" / "store" / "proposal.store.ts"
        svc_path = self.FRONTEND_APP / "services" / "proposal.service.ts"

        for path in (url_state_path, url_state_spec_path, app_path, portal_path, store_path, svc_path):
            self.assertTrue(path.is_file(), msg=f"Missing Angular deep-linking file: {path}")

        url_state_src = url_state_path.read_text(encoding="utf-8")
        app_src = app_path.read_text(encoding="utf-8")
        portal_src = portal_path.read_text(encoding="utf-8")
        store_src = store_path.read_text(encoding="utf-8")
        svc_src = svc_path.read_text(encoding="utf-8")

        for helper_sym in (
            "UI_STATE_STORAGE_KEY",
            "parseDeepLinkSearch(",
            "parsePersistedUiState(",
            "serializePersistedUiState(",
            "resolveInitialUiState(",
            "buildAppUrl(",
            "buildClientShareUrl(",
            "findProposalByIdentifier(",
        ):
            self.assertIn(helper_sym, url_state_src)

        for app_marker in (
            "implements OnInit, OnDestroy",
            "portalMode = signal<PortalViewMode>('client')",
            "resolvingDeepLink = signal<boolean>(false)",
            "missingDeepLinkId = signal<string | null>(null)",
            "window.addEventListener('popstate'",
            "window.removeEventListener('popstate'",
            "resolveInitialUiState(",
            "hydrateInitialProposals(",
            "resolveDeepLinkedProposal(",
            "buildAppUrl(",
            "portal-skeleton",
            "portal-missing",
            '[portalMode]="portalMode()"',
            '(portalModeChange)="setPortalMode($event)"',
        ):
            self.assertIn(app_marker, app_src)

        self.assertIn("portalMode = input<PortalViewMode>('client')", portal_src)
        self.assertIn("portalModeChange = output<PortalViewMode>()", portal_src)
        self.assertIn("buildClientShareUrl(", portal_src)
        self.assertIn("async loadProposal(", store_src)
        self.assertIn("async loadProposal(", svc_src)


class PipelineBoardEnrichmentTests(TestCase):
    REPO_ROOT = Path(settings.BASE_DIR).parent
    FRONTEND_APP = REPO_ROOT / "frontend" / "src" / "app"

    def test_pipeline_board_search_multisort_empty_states_and_quick_actions(self) -> None:
        """PipelineBoardComponent & pipeline-board.utils implement search, multi-column sort, illustrated empty states, and quick actions."""
        utils_path = self.FRONTEND_APP / "features" / "pipeline" / "pipeline-board.utils.ts"
        utils_spec_path = self.FRONTEND_APP / "features" / "pipeline" / "pipeline-board.utils.spec.ts"
        board_path = self.FRONTEND_APP / "components" / "pipeline-board.component.ts"
        app_path = self.FRONTEND_APP / "app.component.ts"

        for path in (utils_path, utils_spec_path, board_path, app_path):
            self.assertTrue(path.is_file(), msg=f"Missing PipelineBoard file: {path}")

        utils_src = utils_path.read_text(encoding="utf-8")
        board_src = board_path.read_text(encoding="utf-8")
        app_src = app_path.read_text(encoding="utf-8")

        for helper_sym in (
            "matchesSearchQuery(",
            "filterProposals(",
            "countProposalsByStatus(",
            "toggleSortCriterion(",
            "sortProposals(",
            "getSortIndicator(",
            "toEurEquivalent(",
        ):
            self.assertIn(helper_sym, utils_src)

        for board_marker in (
            "searchQuery = signal<string>('')",
            "selectedCurrency = signal<FilterCurrency>('all')",
            "sortCriteria = signal<SortCriterion[]>([...DEFAULT_SORT_CRITERIA])",
            "pendingDeleteId = signal<string | null>(null)",
            "sendProposalQuick = output<Proposal>()",
            "duplicateProposal = output<Proposal>()",
            "deleteProposal = output<Proposal>()",
            "copyShareLink = output<Proposal>()",
            '[attr.aria-sort]="ariaSortFor(',
            "empty-illustration",
            "skeleton-rows",
            "resetFilters()",
            "prefers-reduced-motion",
            "tabular-nums",
        ):
            self.assertIn(board_marker, board_src)

        for app_marker in (
            '(sendProposalQuick)="handleStatusChange($event.id, \'sent\')"',
            '(duplicateProposal)="handleDuplicate($event)"',
            '(deleteProposal)="handleDelete($event)"',
            '(copyShareLink)="handleCopyShareLink($event)"',
            "handleDuplicate(",
            "handleDelete(",
            "handleCopyShareLink(",
        ):
            self.assertIn(app_marker, app_src)

        # Ensure zero hardcoded hex literals in new/updated pipeline files
        hex_pattern = re.compile(r"#[0-9a-fA-F]{3,8}\b")
        for ts_path in (utils_path, utils_spec_path, board_path, app_path):
            self.assertIsNone(
                hex_pattern.search(ts_path.read_text(encoding="utf-8")),
                msg=f"Hardcoded hex literal found in {ts_path.name}",
            )






