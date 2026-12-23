from decimal import Decimal, InvalidOperation
import json

from django.db import transaction
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from proposals.engine import (
    generate_proposal_payload,
    generate_reference,
    seed_sample_proposals,
)
from proposals.exceptions import (
    InvalidStateTransitionError,
    MalformedPayloadError,
    MissingFieldError,
    ProposalNotFoundError,
    ValidationError,
    api_error_handler,
)
from proposals.models import LineItem, Milestone, Proposal


def _parse_json_body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MalformedPayloadError("Invalid JSON payload.") from exc
    if not isinstance(data, dict):
        raise MalformedPayloadError("JSON body must be an object.")
    return data


def _extract_str(payload: dict, *keys: str) -> str:
    for key in keys:
        if key in payload and payload[key] is not None:
            value = payload[key]
            if not isinstance(value, str):
                raise ValidationError(
                    f"Field '{key}' must be a string.",
                    details={"field": key},
                )
            stripped = value.strip()
            if stripped:
                return stripped
    return ""


def _to_decimal(value, default: Decimal, field_name: str) -> Decimal:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValidationError(
            f"Field '{field_name}' must be a decimal number.",
            details={"field": field_name},
        )
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            f"Field '{field_name}' must be a valid decimal number.",
            details={"field": field_name},
        ) from exc


def _to_int(value, default: int, field_name: str) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValidationError(
            f"Field '{field_name}' must be an integer.",
            details={"field": field_name},
        )
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            f"Field '{field_name}' must be a valid integer.",
            details={"field": field_name},
        ) from exc


def _get_proposal_or_raise(pk) -> Proposal:
    proposal = (
        Proposal.objects.prefetch_related("line_items", "milestones")
        .filter(pk=pk)
        .first()
    )
    if proposal is None:
        raise ProposalNotFoundError(
            f"Proposal '{pk}' was not found.",
            details={"proposal_id": str(pk)},
        )
    return proposal


@csrf_exempt
@require_GET
@api_error_handler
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
@api_error_handler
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
@api_error_handler
def proposal_list(request: HttpRequest) -> JsonResponse:
    seed_sample_proposals()
    proposals = Proposal.objects.prefetch_related("line_items", "milestones").all()
    serialized = [proposal.to_dict() for proposal in proposals]
    return JsonResponse({"proposals": serialized, "count": len(serialized)})


@csrf_exempt
@require_POST
@api_error_handler
def proposal_generate(request: HttpRequest) -> JsonResponse:
    payload = _parse_json_body(request)

    notes = _extract_str(payload, "notes", "source_notes", "sourceNotes")
    client_name = _extract_str(payload, "client_name", "clientName")
    client_company = _extract_str(payload, "client_company", "clientCompany")
    client_email = _extract_str(payload, "client_email", "clientEmail")
    currency = (_extract_str(payload, "currency") or Proposal.CURRENCY_EUR).upper()
    if currency not in {Proposal.CURRENCY_EUR, Proposal.CURRENCY_USD, Proposal.CURRENCY_XAF}:
        currency = Proposal.CURRENCY_EUR
    lang = _extract_str(payload, "lang", "language") or "en"

    if not notes:
        raise MissingFieldError(
            "Call notes are required to generate a proposal.",
            details={"field": "notes"},
        )
    if not client_name:
        raise MissingFieldError(
            "client_name is required.",
            details={"field": "client_name"},
        )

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
        "tax_rate",
    )
    if tax_rate < Decimal("0.00") or tax_rate > Decimal("100.00"):
        raise ValidationError(
            "tax_rate must be between 0 and 100.",
            details={"field": "tax_rate"},
        )

    deposit_percent = _to_int(
        payload.get("deposit_percent", payload.get("depositPercent", generated.get("deposit_percent", 30))),
        30,
        "deposit_percent",
    )
    if deposit_percent < 0 or deposit_percent > 100:
        raise ValidationError(
            "deposit_percent must be between 0 and 100.",
            details={"field": "deposit_percent"},
        )

    validity_days = _to_int(
        payload.get("validity_days", payload.get("validityDays", generated.get("validity_days", 14))),
        14,
        "validity_days",
    )
    if validity_days < 1 or validity_days > 365:
        raise ValidationError(
            "validity_days must be between 1 and 365.",
            details={"field": "validity_days"},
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
                quantity=_to_decimal(item.get("quantity"), Decimal("1.00"), "quantity"),
                unit_price=_to_decimal(item.get("unit_price"), Decimal("0.00"), "unit_price"),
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
                percentage=_to_int(ms.get("percentage", 30), 30, "percentage"),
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
@api_error_handler
def proposal_detail(request: HttpRequest, pk) -> JsonResponse:
    proposal = _get_proposal_or_raise(pk)

    if request.method == "DELETE":
        proposal_id = str(proposal.id)
        proposal.delete()
        return JsonResponse({"deleted": True, "id": proposal_id})

    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_send(request: HttpRequest, pk) -> JsonResponse:
    proposal = _get_proposal_or_raise(pk)

    if proposal.status not in {Proposal.STATUS_DRAFT, Proposal.STATUS_SENT}:
        raise InvalidStateTransitionError(
            f"Cannot send proposal in status '{proposal.status}'.",
            details={
                "current_status": proposal.status,
                "allowed_statuses": [Proposal.STATUS_DRAFT, Proposal.STATUS_SENT],
            },
        )

    if proposal.status == Proposal.STATUS_DRAFT:
        proposal.status = Proposal.STATUS_SENT
        proposal.save(update_fields=["status"])

    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_sign(request: HttpRequest, pk) -> JsonResponse:
    proposal = _get_proposal_or_raise(pk)
    payload = _parse_json_body(request)
    signer_name = _extract_str(payload, "signerName", "signer_name")

    if not signer_name:
        raise MissingFieldError(
            "signerName is required to sign a proposal.",
            details={"field": "signerName"},
        )

    if proposal.status not in {Proposal.STATUS_DRAFT, Proposal.STATUS_SENT}:
        raise InvalidStateTransitionError(
            f"Proposal in status '{proposal.status}' cannot be signed.",
            details={
                "current_status": proposal.status,
                "allowed_statuses": [Proposal.STATUS_DRAFT, Proposal.STATUS_SENT],
            },
        )

    proposal.status = Proposal.STATUS_SIGNED
    proposal.signed_by_name = signer_name
    proposal.signed_at = timezone.now()
    proposal.save(update_fields=["status", "signed_by_name", "signed_at"])

    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_pay_deposit(request: HttpRequest, pk) -> JsonResponse:
    proposal = _get_proposal_or_raise(pk)

    if proposal.status != Proposal.STATUS_SIGNED:
        raise InvalidStateTransitionError(
            "Proposal must be in SIGNED status before paying the deposit.",
            details={
                "current_status": proposal.status,
                "required_status": Proposal.STATUS_SIGNED,
            },
        )

    proposal.status = Proposal.STATUS_DEPOSIT_PAID
    proposal.deposit_paid_at = timezone.now()
    proposal.save(update_fields=["status", "deposit_paid_at"])

    return JsonResponse(proposal.to_dict())
