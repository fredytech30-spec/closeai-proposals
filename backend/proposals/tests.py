from decimal import Decimal
import json
import os
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase

from proposals.models import LineItem, Milestone, Proposal, ProposalEvent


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

        # Reject pay-deposit in DRAFT
        res_draft = self._post_json(f"/api/proposals/{proposal.id}/pay-deposit/", {})
        self.assertEqual(res_draft.status_code, 400)
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, Proposal.STATUS_DRAFT)

        # Move to SENT and still reject pay-deposit
        self._post_json(f"/api/proposals/{proposal.id}/send/", {})
        res_sent = self._post_json(f"/api/proposals/{proposal.id}/pay-deposit/", {})
        self.assertEqual(res_sent.status_code, 400)

        # Reject sign without signerName
        res_bad_sign = self._post_json(f"/api/proposals/{proposal.id}/sign/", {"signerName": "   "})
        self.assertEqual(res_bad_sign.status_code, 400)

        proposal.refresh_from_db()
        self.assertEqual(proposal.status, Proposal.STATUS_SENT)
        self.assertIsNone(proposal.deposit_paid_at)

    def test_openapi_schema_endpoint(self) -> None:
        """GET /api/schema/ returns a valid OpenAPI 3.0.3 JSON contract."""
        res = self.client.get("/api/schema/")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["openapi"], "3.0.3")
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
