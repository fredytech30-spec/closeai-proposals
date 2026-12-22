from decimal import Decimal, InvalidOperation
import json

from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from proposals.engine import (
    generate_proposal_payload,
    generate_reference,
    seed_sample_proposals,
)
from proposals.models import LineItem, Milestone, Proposal


def _parse_json_body(request: HttpRequest) -> tuple[dict | None, JsonResponse | None]:
    if not request.body:
        return {}, None
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse({"error": "Invalid JSON payload."}, status=400)
    if not isinstance(data, dict):
        return None, JsonResponse({"error": "JSON body must be an object."}, status=400)
    return data, None


def _to_decimal(value, default: Decimal) -> Decimal:
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return default


@csrf_exempt
@require_GET
def api_schema(request: HttpRequest) -> JsonResponse:
    """Return an OpenAPI 3.0.3 JSON specification for the CloseAI REST API."""
    return JsonResponse(
        {
            "openapi": "3.0.3",
            "info": {
                "title": "CloseAI Proposals REST API",
                "version": "1.0.0",
                "description": "B2B Call-to-Proposal, Client E-Signature & 30% Deposit Pipeline API.",
            },
            "paths": {
                "/api/health/": {"get": {"summary": "Service health check"}},
                "/api/schema/": {"get": {"summary": "OpenAPI 3.0.3 JSON schema"}},
                "/api/proposals/": {"get": {"summary": "List all proposals"}},
                "/api/proposals/generate/": {
                    "post": {"summary": "Generate a priced proposal from discovery call notes"}
                },
                "/api/proposals/{id}/": {
                    "get": {"summary": "Retrieve proposal details"},
                    "delete": {"summary": "Delete a proposal and its line items"},
                },
                "/api/proposals/{id}/send/": {"post": {"summary": "Mark proposal as SENT"}},
                "/api/proposals/{id}/sign/": {
                    "post": {"summary": "Record binding client e-signature (SIGNED)"}
                },
                "/api/proposals/{id}/pay-deposit/": {
                    "post": {"summary": "Confirm 30% deposit payment (DEPOSIT_PAID)"}
                },
            },
        }
    )


@csrf_exempt
@require_GET
def health_check(request: HttpRequest) -> JsonResponse:
    return JsonResponse(
        {
            "status": "ok",
            "service": "closeai-backend",
            "timestamp": timezone.now().isoformat(),
        }
    )


@csrf_exempt
@require_GET
def proposal_list(request: HttpRequest) -> JsonResponse:
    seed_sample_proposals()
    proposals = Proposal.objects.prefetch_related("line_items", "milestones").all()
    serialized = [proposal.to_dict() for proposal in proposals]
    return JsonResponse({"proposals": serialized, "count": len(serialized)})


@csrf_exempt
@require_POST
def proposal_generate(request: HttpRequest) -> JsonResponse:
    payload, error_response = _parse_json_body(request)
    if error_response is not None:
        return error_response
    assert payload is not None

    notes = (
        payload.get("notes")
        or payload.get("source_notes")
        or payload.get("sourceNotes")
        or ""
    ).strip()
    client_name = (
        payload.get("client_name")
        or payload.get("clientName")
        or ""
    ).strip()
    client_company = (
        payload.get("client_company")
        or payload.get("clientCompany")
        or ""
    ).strip()
    client_email = (
        payload.get("client_email")
        or payload.get("clientEmail")
        or ""
    ).strip()
    currency = (payload.get("currency") or Proposal.CURRENCY_EUR).upper()
    if currency not in {Proposal.CURRENCY_EUR, Proposal.CURRENCY_USD, Proposal.CURRENCY_XAF}:
        currency = Proposal.CURRENCY_EUR
    lang = (payload.get("lang") or payload.get("language") or "en").strip()

    if not notes:
        return JsonResponse({"error": "Call notes are required to generate a proposal."}, status=400)
    if not client_name:
        return JsonResponse({"error": "client_name is required."}, status=400)

    generated = generate_proposal_payload(
        notes=notes,
        client_name=client_name,
        client_company=client_company,
        currency=currency,
        lang=lang,
    )

    tax_rate = _to_decimal(
        payload.get("tax_rate", payload.get("taxRate", generated.get("tax_rate"))),
        Decimal("20.00"),
    )
    deposit_percent = int(
        payload.get("deposit_percent", payload.get("depositPercent", generated.get("deposit_percent", 30)))
    )
    validity_days = int(
        payload.get("validity_days", payload.get("validityDays", generated.get("validity_days", 14)))
    )

    with transaction.atomic():
        proposal = Proposal.objects.create(
            reference=generate_reference(),
            title=generated["title"],
            client_name=client_name,
            client_company=client_company,
            client_email=client_email,
            currency=currency,
            status=Proposal.STATUS_DRAFT,
            executive_summary=generated.get("executive_summary", ""),
            deliverables=generated.get("deliverables", []),
            tax_rate=tax_rate,
            deposit_percent=deposit_percent,
            validity_days=validity_days,
            source_notes=notes,
        )

        line_items = [
            LineItem(
                proposal=proposal,
                title=str(item.get("title", "Consulting Service"))[:255],
                description=str(item.get("description", "")),
                quantity=_to_decimal(item.get("quantity"), Decimal("1.00")),
                unit_price=_to_decimal(item.get("unit_price"), Decimal("0.00")),
            )
            for item in generated.get("line_items", [])
        ]
        if line_items:
            LineItem.objects.bulk_create(line_items)

        milestones = [
            Milestone(
                proposal=proposal,
                title=str(ms.get("title", "Project Milestone"))[:255],
                due_offset=str(ms.get("due_offset", ""))[:120],
                percentage=int(ms.get("percentage", 30)),
            )
            for ms in generated.get("milestones", [])
        ]
        if milestones:
            Milestone.objects.bulk_create(milestones)

    proposal = Proposal.objects.prefetch_related("line_items", "milestones").get(pk=proposal.pk)
    result = proposal.to_dict()
    result["engine"] = generated.get("engine", "deterministic")
    return JsonResponse(result, status=201)


@csrf_exempt
@require_http_methods(["GET", "DELETE"])
def proposal_detail(request: HttpRequest, pk) -> JsonResponse:
    proposal = get_object_or_404(
        Proposal.objects.prefetch_related("line_items", "milestones"),
        pk=pk,
    )

    if request.method == "DELETE":
        proposal_id = str(proposal.id)
        proposal.delete()
        return JsonResponse({"deleted": True, "id": proposal_id})

    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
def proposal_send(request: HttpRequest, pk) -> JsonResponse:
    proposal = get_object_or_404(
        Proposal.objects.prefetch_related("line_items", "milestones"),
        pk=pk,
    )

    if proposal.status not in {Proposal.STATUS_DRAFT, Proposal.STATUS_SENT}:
        return JsonResponse(
            {"error": f"Cannot send proposal in status '{proposal.status}'."},
            status=400,
        )

    if proposal.status == Proposal.STATUS_DRAFT:
        proposal.status = Proposal.STATUS_SENT
        proposal.save(update_fields=["status"])

    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
def proposal_sign(request: HttpRequest, pk) -> JsonResponse:
    proposal = get_object_or_404(
        Proposal.objects.prefetch_related("line_items", "milestones"),
        pk=pk,
    )

    payload, error_response = _parse_json_body(request)
    if error_response is not None:
        return error_response
    assert payload is not None

    signer_name = (
        payload.get("signerName")
        or payload.get("signer_name")
        or ""
    ).strip()

    if not signer_name:
        return JsonResponse({"error": "signerName is required to sign a proposal."}, status=400)

    if proposal.status not in {Proposal.STATUS_DRAFT, Proposal.STATUS_SENT}:
        return JsonResponse(
            {"error": f"Proposal in status '{proposal.status}' cannot be signed."},
            status=400,
        )

    proposal.status = Proposal.STATUS_SIGNED
    proposal.signed_by_name = signer_name
    proposal.signed_at = timezone.now()
    proposal.save(update_fields=["status", "signed_by_name", "signed_at"])

    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
def proposal_pay_deposit(request: HttpRequest, pk) -> JsonResponse:
    proposal = get_object_or_404(
        Proposal.objects.prefetch_related("line_items", "milestones"),
        pk=pk,
    )

    if proposal.status != Proposal.STATUS_SIGNED:
        return JsonResponse(
            {"error": "Proposal must be in SIGNED status before paying the deposit."},
            status=400,
        )

    proposal.status = Proposal.STATUS_DEPOSIT_PAID
    proposal.deposit_paid_at = timezone.now()
    proposal.save(update_fields=["status", "deposit_paid_at"])

    return JsonResponse(proposal.to_dict())
