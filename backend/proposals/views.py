import ipaddress
import json

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from proposals.exceptions import (
    MalformedPayloadError,
    ValidationError,
    api_error_handler,
)
from proposals.exporters import build_proposals_csv_filename, export_proposals_csv
from proposals.models import Proposal
from proposals.services import (
    delete_proposal,
    duplicate_proposal,
    generate_proposal,
    generate_proposal_follow_up,
    get_proposal,
    get_proposal_analytics,
    get_public_proposal,
    list_proposal_events,
    list_proposals,
    list_proposals_for_export,
    normalize_proposal_filters,
    pay_proposal_deposit,
    pay_public_proposal_deposit,
    send_proposal,
    sign_proposal,
    sign_public_proposal,
    update_proposal,
)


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


def _extract_optional_raw_str(payload: dict, *keys: str) -> str:
    for key in keys:
        if key in payload and payload[key] is not None:
            value = payload[key]
            if not isinstance(value, str):
                raise ValidationError(
                    f"Field '{key}' must be a string.",
                    details={"field": key},
                )
            return value.strip()
    return ""


def _extract_client_ip(request: HttpRequest) -> str | None:
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
    candidates = []
    if forwarded_for:
        candidates.append(forwarded_for.split(",", 1)[0].strip())
    remote_addr = (request.META.get("REMOTE_ADDR") or "").strip()
    if remote_addr:
        candidates.append(remote_addr)

    for candidate in candidates:
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return None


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
                "/api/proposals/": {
                    "get": {
                        "summary": "List proposals with optional status, currency, and search (?status=&currency=&q=) filters"
                    }
                },
                "/api/proposals/analytics/": {
                    "get": {
                        "summary": "Retrieve ORM-aggregated pipeline KPIs, weighted revenue forecast, and engagement analytics"
                    }
                },
                "/api/proposals/export.csv": {
                    "get": {
                        "summary": "Export filtered proposals as an accounting-ready UTF-8 BOM CSV with formula-injection protection"
                    }
                },
                "/api/proposals/generate/": {
                    "post": {"summary": "Generate a priced proposal from discovery call notes"}
                },
                "/api/proposals/{id}/": {
                    "get": {"summary": "Retrieve proposal details"},
                    "patch": {
                        "summary": "Live-edit proposal metadata, line items, and milestones (100% guard + optimistic locking)"
                    },
                    "delete": {"summary": "Delete a proposal and its line items"},
                },
                "/api/proposals/{id}/duplicate/": {
                    "post": {"summary": "Duplicate a proposal into a fresh DRAFT"}
                },
                "/api/proposals/{id}/events/": {
                    "get": {"summary": "Retrieve the immutable audit event timeline for a proposal"}
                },
                "/api/proposals/{id}/follow-up/": {
                    "post": {
                        "summary": "Generate a 3-tone (consultative, executive, urgent) FR/EN follow-up message"
                    }
                },
                "/api/proposals/{id}/send/": {"post": {"summary": "Mark proposal as SENT"}},
                "/api/proposals/{id}/sign/": {
                    "post": {"summary": "Record binding client e-signature (SIGNED)"}
                },
                "/api/proposals/{id}/pay-deposit/": {
                    "post": {"summary": "Confirm 30% deposit payment (DEPOSIT_PAID)"}
                },
                "/api/public/proposals/{token}/": {
                    "get": {
                        "summary": "Retrieve signed-token client portal view with atomic view_count tracking"
                    }
                },
                "/api/public/proposals/{token}/sign/": {
                    "post": {
                        "summary": "Record binding client e-signature via signed public portal token"
                    }
                },
                "/api/public/proposals/{token}/pay-deposit/": {
                    "post": {
                        "summary": "Confirm client deposit payment via signed public portal token"
                    }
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
    raw_status = request.GET.get("status")
    raw_currency = request.GET.get("currency")
    raw_q = request.GET.get("q")
    filters = normalize_proposal_filters(
        status=raw_status,
        currency=raw_currency,
        q=raw_q,
    )
    proposals = list_proposals(
        status=raw_status,
        currency=raw_currency,
        q=raw_q,
        seed_if_empty=True,
    )
    serialized = [proposal.to_dict() for proposal in proposals]
    return JsonResponse(
        {
            "proposals": serialized,
            "count": len(serialized),
            "filters": {
                "status": ",".join(filters["statuses"]) if filters["statuses"] else None,
                "currency": ",".join(filters["currencies"]) if filters["currencies"] else None,
                "q": filters["q"] or None,
            },
        }
    )


@csrf_exempt
@require_GET
@api_error_handler
def proposal_analytics(request: HttpRequest) -> JsonResponse:
    analytics = get_proposal_analytics(
        status=request.GET.get("status"),
        currency=request.GET.get("currency"),
        q=request.GET.get("q"),
        seed_if_empty=True,
    )
    return JsonResponse(analytics)


@csrf_exempt
@require_GET
@api_error_handler
def proposal_export_csv(request: HttpRequest) -> HttpResponse:
    raw_status = request.GET.get("status")
    raw_currency = request.GET.get("currency")
    raw_q = request.GET.get("q")
    filters = normalize_proposal_filters(
        status=raw_status,
        currency=raw_currency,
        q=raw_q,
    )
    proposals = list_proposals_for_export(
        status=raw_status,
        currency=raw_currency,
        q=raw_q,
        seed_if_empty=True,
    )
    csv_payload = export_proposals_csv(proposals, include_bom=True)
    filename = build_proposals_csv_filename(
        statuses=filters["statuses"],
        currencies=filters["currencies"],
    )
    response = HttpResponse(
        csv_payload.encode("utf-8"),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Export-Count"] = str(len(proposals))
    return response


@csrf_exempt
@require_POST
@api_error_handler
def proposal_generate(request: HttpRequest) -> JsonResponse:
    payload = _parse_json_body(request)

    notes = _extract_str(payload, "notes", "source_notes", "sourceNotes")
    client_name = _extract_str(payload, "client_name", "clientName")
    client_company = _extract_str(payload, "client_company", "clientCompany")
    client_email = _extract_str(payload, "client_email", "clientEmail")
    currency = _extract_str(payload, "currency") or Proposal.Currency.EUR
    lang = _extract_str(payload, "lang", "language") or "en"

    proposal, engine_name = generate_proposal(
        notes=notes,
        client_name=client_name,
        client_company=client_company,
        client_email=client_email,
        currency=currency,
        lang=lang,
        tax_rate=payload.get("tax_rate", payload.get("taxRate")),
        deposit_percent=payload.get("deposit_percent", payload.get("depositPercent")),
        validity_days=payload.get("validity_days", payload.get("validityDays")),
        client_ip=_extract_client_ip(request),
    )

    result = proposal.to_dict()
    result["engine"] = engine_name
    return JsonResponse(result, status=201)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
@api_error_handler
def proposal_detail(request: HttpRequest, pk) -> JsonResponse:
    if request.method == "DELETE":
        proposal_id = delete_proposal(pk)
        return JsonResponse({"deleted": True, "id": proposal_id})

    if request.method == "PATCH":
        payload = _parse_json_body(request)
        proposal = update_proposal(
            pk,
            payload,
            client_ip=_extract_client_ip(request),
        )
        return JsonResponse(proposal.to_dict())

    proposal = get_proposal(pk)
    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_duplicate(request: HttpRequest, pk) -> JsonResponse:
    duplicated = duplicate_proposal(pk, client_ip=_extract_client_ip(request))
    return JsonResponse(duplicated.to_dict(), status=201)


@csrf_exempt
@require_GET
@api_error_handler
def proposal_events(request: HttpRequest, pk) -> JsonResponse:
    proposal, events, total_count = list_proposal_events(
        pk,
        event_type=request.GET.get("event_type"),
        order=request.GET.get("order") or "desc",
        limit=request.GET.get("limit"),
    )
    serialized = [event.to_dict() for event in events]
    return JsonResponse(
        {
            "proposal_id": str(proposal.id),
            "reference": proposal.reference,
            "count": len(serialized),
            "total_count": total_count,
            "events": serialized,
        }
    )


@csrf_exempt
@require_POST
@api_error_handler
def proposal_send(request: HttpRequest, pk) -> JsonResponse:
    proposal = send_proposal(pk, client_ip=_extract_client_ip(request))
    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_sign(request: HttpRequest, pk) -> JsonResponse:
    payload = _parse_json_body(request)
    signer_name = _extract_str(payload, "signerName", "signer_name")
    signature_image = _extract_optional_raw_str(payload, "signatureImage", "signature_image")
    proposal = sign_proposal(
        pk,
        signer_name=signer_name,
        signature_image=signature_image,
        client_ip=_extract_client_ip(request),
    )
    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_pay_deposit(request: HttpRequest, pk) -> JsonResponse:
    proposal = pay_proposal_deposit(pk, client_ip=_extract_client_ip(request))
    return JsonResponse(proposal.to_dict())


@csrf_exempt
@require_POST
@api_error_handler
def proposal_follow_up(request: HttpRequest, pk) -> JsonResponse:
    payload = _parse_json_body(request)
    tone = _extract_str(payload, "tone") or "consultative"
    lang = _extract_str(payload, "lang", "language") or "en"
    custom_context = _extract_optional_raw_str(
        payload,
        "custom_context",
        "customContext",
        "context",
    )
    public_url = _extract_optional_raw_str(payload, "public_url", "publicUrl")

    proposal, follow_up = generate_proposal_follow_up(
        pk,
        tone=tone,
        lang=lang,
        custom_context=custom_context,
        public_url=public_url,
        client_ip=_extract_client_ip(request),
    )

    return JsonResponse(
        {
            "proposal_id": str(proposal.id),
            "reference": proposal.reference,
            "status": proposal.status,
            "events_count": proposal._resolve_events_count(),
            **follow_up,
            "follow_up": follow_up,
        }
    )


@csrf_exempt
@require_GET
@api_error_handler
def public_proposal_detail(request: HttpRequest, token: str) -> JsonResponse:
    proposal = get_public_proposal(
        token,
        track_view=True,
        client_ip=_extract_client_ip(request),
    )
    return JsonResponse(proposal.to_public_dict())


@csrf_exempt
@require_POST
@api_error_handler
def public_proposal_sign(request: HttpRequest, token: str) -> JsonResponse:
    payload = _parse_json_body(request)
    signer_name = _extract_str(payload, "signerName", "signer_name")
    signature_image = _extract_optional_raw_str(payload, "signatureImage", "signature_image")
    proposal = sign_public_proposal(
        token,
        signer_name=signer_name,
        signature_image=signature_image,
        client_ip=_extract_client_ip(request),
    )
    return JsonResponse(proposal.to_public_dict())


@csrf_exempt
@require_POST
@api_error_handler
def public_proposal_pay_deposit(request: HttpRequest, token: str) -> JsonResponse:
    _parse_json_body(request)
    proposal = pay_public_proposal_deposit(
        token,
        client_ip=_extract_client_ip(request),
    )
    return JsonResponse(proposal.to_public_dict())
