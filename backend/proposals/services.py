from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import logging
import re
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import (
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
    prefetch_related_objects,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from proposals.engine import (
    FOLLOW_UP_LANGS,
    FOLLOW_UP_TONES,
    generate_follow_up_payload,
    generate_proposal_payload,
    generate_reference,
    seed_sample_proposals,
)
from proposals.exceptions import (
    InvalidStateTransitionError,
    MissingFieldError,
    ProposalLockedError,
    ProposalNotFoundError,
    ValidationError,
    VersionConflictError,
)
from proposals.models import LineItem, Milestone, Proposal, ProposalEvent
from proposals.tokens import verify_public_token

logger = logging.getLogger("proposals")

MAX_SIGNATURE_IMAGE_LENGTH = 512_000
_ALLOWED_SIGNATURE_DATA_URI_RE = re.compile(
    r"^data:image/(?:png|jpeg|jpg|webp|svg\+xml);base64,[A-Za-z0-9+/=]+$",
    re.IGNORECASE,
)

# Explicit Finite State Machine transitions for Proposal.Status.
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    Proposal.Status.DRAFT: frozenset({Proposal.Status.SENT, Proposal.Status.SIGNED}),
    Proposal.Status.SENT: frozenset({Proposal.Status.SENT, Proposal.Status.SIGNED}),
    Proposal.Status.SIGNED: frozenset({Proposal.Status.DEPOSIT_PAID}),
    Proposal.Status.DEPOSIT_PAID: frozenset(),
}


def can_transition(current_status: str, target_status: str) -> bool:
    """Return True when the FSM permits transitioning from `current_status` to `target_status`."""
    return target_status in ALLOWED_TRANSITIONS.get(current_status, frozenset())


def assert_transition(proposal: Proposal, target_status: str) -> None:
    """Raise `InvalidStateTransitionError` (409) when `target_status` is invalid from current state."""
    if can_transition(proposal.status, target_status):
        return
    allowed = sorted(ALLOWED_TRANSITIONS.get(proposal.status, frozenset()))
    raise InvalidStateTransitionError(
        f"Cannot transition proposal from '{proposal.status}' to '{target_status}'.",
        details={
            "current_status": proposal.status,
            "target_status": target_status,
            "allowed_statuses": allowed,
        },
    )


def _to_decimal(value: Any, default: Decimal, field_name: str) -> Decimal:
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ValidationError(
            f"Field '{field_name}' must be a decimal number.",
            details={"field": field_name},
        )
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(
            f"Field '{field_name}' must be a valid decimal number.",
            details={"field": field_name},
        ) from exc
    if not parsed.is_finite():
        raise ValidationError(
            f"Field '{field_name}' must be a finite decimal number.",
            details={"field": field_name},
        )
    return parsed


def _to_int(value: Any, default: int, field_name: str) -> int:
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


def validate_signature_image(signature_image: str | None) -> str:
    """Validate optional base64 image data URI used on e-signature capture."""
    if not signature_image:
        return ""
    cleaned = signature_image.strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_SIGNATURE_IMAGE_LENGTH:
        raise ValidationError(
            f"signature_image exceeds maximum length ({MAX_SIGNATURE_IMAGE_LENGTH} chars).",
            details={"field": "signature_image"},
        )
    if not _ALLOWED_SIGNATURE_DATA_URI_RE.match(cleaned):
        raise ValidationError(
            "signature_image must be a valid base64 image data URI (png, jpeg, webp, or svg+xml).",
            details={"field": "signature_image"},
        )
    return cleaned


def compute_signature_hash(
    *,
    proposal_id: str,
    reference: str,
    total: Decimal | str,
    currency: str,
    signer_name: str,
    signed_at_iso: str,
    signed_ip: str | None = None,
    signature_image: str = "",
) -> str:
    """Compute a deterministic SHA-256 tamper-evident digest for a binding proposal e-signature."""
    image_digest = (
        hashlib.sha256(signature_image.encode("utf-8")).hexdigest()
        if signature_image
        else ""
    )
    canonical_payload = {
        "proposal_id": str(proposal_id),
        "reference": reference,
        "total": f"{Decimal(str(total)):.2f}",
        "currency": currency,
        "signer_name": signer_name,
        "signed_at": signed_at_iso,
        "signed_ip": signed_ip or "",
        "signature_image_sha256": image_digest,
    }
    encoded = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def record_proposal_event(
    proposal: Proposal,
    event_type: str,
    *,
    actor: str = "system",
    ip_address: str | None = None,
    payload: dict[str, Any] | None = None,
) -> ProposalEvent:
    """Append an immutable audit event entry to `ProposalEvent`."""
    return ProposalEvent.objects.create(
        proposal=proposal,
        event_type=event_type,
        actor=(actor or "system")[:255],
        ip_address=ip_address,
        payload=payload or {},
    )


def _get_locked_proposal_or_raise(pk) -> Proposal:
    proposal = Proposal.objects.select_for_update().filter(pk=pk).first()
    if proposal is None:
        raise ProposalNotFoundError(
            f"Proposal '{pk}' was not found.",
            details={"proposal_id": str(pk)},
        )
    return proposal


def get_proposal(pk) -> Proposal:
    """Fetch a single proposal with prefetched line items, milestones, and annotated events_count, or raise 404."""
    proposal = (
        Proposal.objects.prefetch_related("line_items", "milestones")
        .annotate(_events_count=Count("events", distinct=True))
        .filter(pk=pk)
        .first()
    )
    if proposal is None:
        raise ProposalNotFoundError(
            f"Proposal '{pk}' was not found.",
            details={"proposal_id": str(pk)},
        )
    return proposal


STATUS_PIPELINE_WEIGHTS: dict[str, Decimal] = {
    Proposal.Status.DRAFT: Decimal("0.15"),
    Proposal.Status.SENT: Decimal("0.45"),
    Proposal.Status.SIGNED: Decimal("0.85"),
    Proposal.Status.DEPOSIT_PAID: Decimal("1.00"),
}

MAX_SEARCH_QUERY_LENGTH = 200


def _quantize_money(value: Decimal | int | float | None) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _parse_filter_choices(
    raw_value: str | None,
    *,
    field_name: str,
    allowed_values: list[str] | tuple[str, ...],
) -> list[str]:
    if raw_value is None:
        return []
    if not isinstance(raw_value, str):
        raise ValidationError(
            f"Query parameter '{field_name}' must be a string.",
            details={"field": field_name},
        )
    cleaned = raw_value.strip()
    if not cleaned:
        return []

    tokens = [part.strip().upper() for part in cleaned.split(",") if part.strip()]
    if not tokens:
        return []

    unique_tokens = list(dict.fromkeys(tokens))
    allowed_set = set(allowed_values)
    invalid = [token for token in unique_tokens if token not in allowed_set]
    if invalid:
        raise ValidationError(
            f"Unsupported {field_name} filter '{invalid[0]}'.",
            details={
                "field": field_name,
                "invalid": invalid,
                "allowed": list(allowed_values),
            },
        )
    return unique_tokens


def normalize_proposal_filters(
    *,
    status: str | None = None,
    currency: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    """Validate and normalize proposal list/analytics query filters."""
    statuses = _parse_filter_choices(
        status,
        field_name="status",
        allowed_values=list(Proposal.Status.values),
    )
    currencies = _parse_filter_choices(
        currency,
        field_name="currency",
        allowed_values=list(Proposal.Currency.values),
    )

    if q is not None and not isinstance(q, str):
        raise ValidationError(
            "Query parameter 'q' must be a string.",
            details={"field": "q"},
        )
    clean_q = (q or "").strip()
    if len(clean_q) > MAX_SEARCH_QUERY_LENGTH:
        raise ValidationError(
            f"Query parameter 'q' must not exceed {MAX_SEARCH_QUERY_LENGTH} characters.",
            details={"field": "q", "max_length": MAX_SEARCH_QUERY_LENGTH},
        )

    return {
        "statuses": statuses,
        "currencies": currencies,
        "q": clean_q,
    }


def build_proposals_queryset(
    *,
    status: str | None = None,
    currency: str | None = None,
    q: str | None = None,
    seed_if_empty: bool = True,
) -> tuple[QuerySet[Proposal], dict[str, Any]]:
    """Build a filtered Proposal QuerySet with validated status, currency, and search query."""
    filters = normalize_proposal_filters(status=status, currency=currency, q=q)
    if seed_if_empty:
        seed_sample_proposals()

    queryset = Proposal.objects.all()
    if filters["statuses"]:
        queryset = queryset.filter(status__in=filters["statuses"])
    if filters["currencies"]:
        queryset = queryset.filter(currency__in=filters["currencies"])
    if filters["q"]:
        term = filters["q"]
        queryset = queryset.filter(
            Q(reference__icontains=term)
            | Q(title__icontains=term)
            | Q(client_name__icontains=term)
            | Q(client_company__icontains=term)
            | Q(client_email__icontains=term)
        )
    return queryset, filters


def list_proposals(
    *,
    status: str | None = None,
    currency: str | None = None,
    q: str | None = None,
    seed_if_empty: bool = True,
) -> list[Proposal]:
    """Return filtered proposals ordered by newest first, seeding sample deals on empty DB."""
    queryset, _ = build_proposals_queryset(
        status=status,
        currency=currency,
        q=q,
        seed_if_empty=seed_if_empty,
    )
    return list(
        queryset.prefetch_related("line_items", "milestones")
        .annotate(_events_count=Count("events", distinct=True))
    )


def list_proposals_for_export(
    *,
    status: str | None = None,
    currency: str | None = None,
    q: str | None = None,
    seed_if_empty: bool = True,
) -> list[Proposal]:
    """Return filtered proposals with prefetched line_items for N+1-free CSV accounting export."""
    queryset, _ = build_proposals_queryset(
        status=status,
        currency=currency,
        q=q,
        seed_if_empty=seed_if_empty,
    )
    return list(queryset.prefetch_related("line_items"))


def get_proposal_analytics(
    *,
    status: str | None = None,
    currency: str | None = None,
    q: str | None = None,
    seed_if_empty: bool = True,
) -> dict[str, Any]:
    """Compute pipeline KPIs, weighted revenue forecast, and engagement metrics via ORM without N+1."""
    queryset, filters = build_proposals_queryset(
        status=status,
        currency=currency,
        q=q,
        seed_if_empty=seed_if_empty,
    )

    line_subtotal_sq = (
        LineItem.objects.filter(proposal_id=OuterRef("pk"))
        .values("proposal_id")
        .annotate(
            item_subtotal=Sum(
                F("quantity") * F("unit_price"),
                output_field=DecimalField(max_digits=20, decimal_places=2),
            )
        )
        .values("item_subtotal")[:1]
    )

    subtotal_expr = Coalesce(
        Subquery(line_subtotal_sq, output_field=DecimalField(max_digits=20, decimal_places=2)),
        Value(Decimal("0.00")),
        output_field=DecimalField(max_digits=20, decimal_places=2),
    )
    tax_expr = ExpressionWrapper(
        subtotal_expr * F("tax_rate") / Value(Decimal("100.00")),
        output_field=DecimalField(max_digits=20, decimal_places=2),
    )
    total_expr = ExpressionWrapper(
        subtotal_expr + tax_expr,
        output_field=DecimalField(max_digits=20, decimal_places=2),
    )
    deposit_expr = ExpressionWrapper(
        total_expr * F("deposit_percent") / Value(Decimal("100.00")),
        output_field=DecimalField(max_digits=20, decimal_places=2),
    )

    grouped_rows = list(
        queryset.annotate(
            _subtotal=subtotal_expr,
            _tax=tax_expr,
            _total=total_expr,
            _deposit=deposit_expr,
        )
        .values("status", "currency")
        .annotate(
            proposal_count=Count("id"),
            total_views=Coalesce(Sum("view_count"), 0),
            viewed_count=Count("id", filter=Q(view_count__gt=0)),
            gross_subtotal=Coalesce(Sum("_subtotal"), Value(Decimal("0.00"))),
            gross_tax=Coalesce(Sum("_tax"), Value(Decimal("0.00"))),
            gross_total=Coalesce(Sum("_total"), Value(Decimal("0.00"))),
            deposit_total=Coalesce(Sum("_deposit"), Value(Decimal("0.00"))),
        )
    )

    total_events = ProposalEvent.objects.filter(proposal__in=queryset).count()

    status_buckets: dict[str, dict[str, Any]] = {
        st: {
            "status": st,
            "weight": float(STATUS_PIPELINE_WEIGHTS[st]),
            "count": 0,
            "currencies": {},
        }
        for st in Proposal.Status.values
    }
    currency_buckets: dict[str, dict[str, Decimal | int]] = {}

    total_proposals = 0
    total_views = 0
    viewed_proposals_count = 0

    for row in grouped_rows:
        st = row["status"]
        curr = row["currency"]
        count = int(row["proposal_count"] or 0)
        views = int(row["total_views"] or 0)
        viewed = int(row["viewed_count"] or 0)
        gross_subtotal = _quantize_money(row["gross_subtotal"])
        gross_tax = _quantize_money(row["gross_tax"])
        gross_total = _quantize_money(row["gross_total"])
        deposit_total = _quantize_money(row["deposit_total"])
        weight = STATUS_PIPELINE_WEIGHTS.get(st, Decimal("0.00"))
        weighted_total = _quantize_money(gross_total * weight)

        total_proposals += count
        total_views += views
        viewed_proposals_count += viewed

        st_bucket = status_buckets[st]
        st_bucket["count"] += count
        st_bucket["currencies"][curr] = {
            "count": count,
            "gross_subtotal": float(gross_subtotal),
            "gross_tax": float(gross_tax),
            "gross_total": float(gross_total),
            "weighted_total": float(weighted_total),
            "deposit_total": float(deposit_total),
        }

        curr_bucket = currency_buckets.setdefault(
            curr,
            {
                "count": 0,
                "gross_subtotal": Decimal("0.00"),
                "gross_tax": Decimal("0.00"),
                "gross_total": Decimal("0.00"),
                "weighted_total": Decimal("0.00"),
                "signed_or_paid_total": Decimal("0.00"),
                "deposit_expected_total": Decimal("0.00"),
                "deposit_collected_total": Decimal("0.00"),
            },
        )
        curr_bucket["count"] += count
        curr_bucket["gross_subtotal"] += gross_subtotal
        curr_bucket["gross_tax"] += gross_tax
        curr_bucket["gross_total"] += gross_total
        curr_bucket["weighted_total"] += weighted_total
        curr_bucket["deposit_expected_total"] += deposit_total
        if st in {Proposal.Status.SIGNED, Proposal.Status.DEPOSIT_PAID}:
            curr_bucket["signed_or_paid_total"] += gross_total
        if st == Proposal.Status.DEPOSIT_PAID:
            curr_bucket["deposit_collected_total"] += deposit_total

    by_status: list[dict[str, Any]] = []
    for st in Proposal.Status.values:
        bucket = status_buckets[st]
        share = round((bucket["count"] / total_proposals) * 100, 2) if total_proposals else 0.0
        by_status.append(
            {
                "status": bucket["status"],
                "weight": bucket["weight"],
                "count": bucket["count"],
                "share_percent": share,
                "currencies": {
                    curr: bucket["currencies"][curr]
                    for curr in sorted(bucket["currencies"])
                },
            }
        )

    by_currency = {
        curr: {
            "currency": curr,
            "count": int(vals["count"]),
            "gross_subtotal": float(_quantize_money(vals["gross_subtotal"])),
            "gross_tax": float(_quantize_money(vals["gross_tax"])),
            "gross_total": float(_quantize_money(vals["gross_total"])),
            "weighted_total": float(_quantize_money(vals["weighted_total"])),
            "signed_or_paid_total": float(_quantize_money(vals["signed_or_paid_total"])),
            "deposit_expected_total": float(_quantize_money(vals["deposit_expected_total"])),
            "deposit_collected_total": float(_quantize_money(vals["deposit_collected_total"])),
        }
        for curr, vals in sorted(currency_buckets.items())
    }

    draft_count = status_buckets[Proposal.Status.DRAFT]["count"]
    sent_count = status_buckets[Proposal.Status.SENT]["count"]
    signed_count = status_buckets[Proposal.Status.SIGNED]["count"]
    deposit_paid_count = status_buckets[Proposal.Status.DEPOSIT_PAID]["count"]
    sent_or_beyond_count = sent_count + signed_count + deposit_paid_count
    signed_or_beyond_count = signed_count + deposit_paid_count

    signature_rate_percent = (
        round((signed_or_beyond_count / sent_or_beyond_count) * 100, 2)
        if sent_or_beyond_count
        else 0.0
    )
    deposit_conversion_percent = (
        round((deposit_paid_count / signed_or_beyond_count) * 100, 2)
        if signed_or_beyond_count
        else 0.0
    )
    win_rate_percent = (
        round((deposit_paid_count / total_proposals) * 100, 2)
        if total_proposals
        else 0.0
    )
    avg_views = round(total_views / total_proposals, 2) if total_proposals else 0.0

    return {
        "filters": {
            "status": ",".join(filters["statuses"]) if filters["statuses"] else None,
            "currency": ",".join(filters["currencies"]) if filters["currencies"] else None,
            "q": filters["q"] or None,
        },
        "summary": {
            "total_proposals": total_proposals,
            "draft_count": draft_count,
            "sent_count": sent_count,
            "signed_count": signed_count,
            "deposit_paid_count": deposit_paid_count,
            "sent_or_beyond_count": sent_or_beyond_count,
            "signed_or_beyond_count": signed_or_beyond_count,
            "signature_rate_percent": signature_rate_percent,
            "deposit_conversion_percent": deposit_conversion_percent,
            "win_rate_percent": win_rate_percent,
        },
        "engagement": {
            "total_views": total_views,
            "viewed_proposals_count": viewed_proposals_count,
            "avg_views_per_proposal": avg_views,
            "total_events": total_events,
        },
        "weights": {st: float(w) for st, w in STATUS_PIPELINE_WEIGHTS.items()},
        "by_status": by_status,
        "by_currency": by_currency,
    }


def list_proposal_events(
    pk,
    *,
    event_type: str | None = None,
    order: str = "desc",
    limit: Any = None,
) -> tuple[Proposal, list[ProposalEvent], int]:
    """Return a proposal's immutable audit timeline with optional event_type, ordering, and limit."""
    proposal = Proposal.objects.filter(pk=pk).first()
    if proposal is None:
        raise ProposalNotFoundError(
            f"Proposal '{pk}' was not found.",
            details={"proposal_id": str(pk)},
        )

    queryset = ProposalEvent.objects.filter(proposal_id=proposal.id)

    if event_type is not None and event_type.strip():
        normalized_type = event_type.strip().upper()
        if normalized_type not in ProposalEvent.EventType.values:
            raise ValidationError(
                f"Unsupported event_type '{normalized_type}'.",
                details={
                    "field": "event_type",
                    "allowed": list(ProposalEvent.EventType.values),
                },
            )
        queryset = queryset.filter(event_type=normalized_type)

    normalized_order = (order or "desc").strip().lower()
    if normalized_order == "desc":
        queryset = queryset.order_by("-created_at", "-id")
    elif normalized_order == "asc":
        queryset = queryset.order_by("created_at", "id")
    else:
        raise ValidationError(
            "Field 'order' must be 'asc' or 'desc'.",
            details={"field": "order", "allowed": ["asc", "desc"]},
        )

    if limit is not None and str(limit).strip() != "":
        parsed_limit = _to_strict_int(limit, "limit")
        if parsed_limit < 1 or parsed_limit > 200:
            raise ValidationError(
                "Field 'limit' must be between 1 and 200.",
                details={"field": "limit"},
            )
        total_count = queryset.count()
        events = list(queryset[:parsed_limit])
        return proposal, events, total_count

    events = list(queryset)
    return proposal, events, len(events)


def delete_proposal(pk, *, actor: str = "studio") -> str:
    """Delete a proposal atomically with row lock and return its UUID string."""
    with transaction.atomic():
        proposal = _get_locked_proposal_or_raise(pk)
        proposal_id = str(proposal.id)
        reference = proposal.reference
        proposal.delete()
    logger.info("proposal_deleted id=%s reference=%s actor=%s", proposal_id, reference, actor)
    return proposal_id


MAX_REFERENCE_RETRY_ATTEMPTS = 5


def _create_proposal_with_unique_reference(**fields: Any) -> Proposal:
    """Create a Proposal inside a savepoint retry loop to prevent reference unique collisions."""
    last_exc: IntegrityError | None = None
    for attempt in range(MAX_REFERENCE_RETRY_ATTEMPTS):
        candidate_ref = generate_reference(attempt=attempt)
        try:
            with transaction.atomic():
                return Proposal.objects.create(reference=candidate_ref, **fields)
        except IntegrityError as exc:
            last_exc = exc
            if "reference" not in str(exc).lower() and not Proposal.objects.filter(
                reference=candidate_ref
            ).exists():
                raise
    assert last_exc is not None
    raise last_exc


def _clone_children_and_record_created(
    proposal: Proposal,
    *,
    line_items_data: list[dict[str, Any]],
    milestones_data: list[dict[str, Any]],
    actor: str,
    ip_address: str | None,
    event_payload: dict[str, Any],
) -> None:
    line_items = [
        LineItem(
            proposal=proposal,
            title=str(item.get("title", "Consulting Service"))[:255],
            description=str(item.get("description", "")),
            quantity=_to_decimal(item.get("quantity"), Decimal("1.00"), "quantity"),
            unit_price=_to_decimal(item.get("unit_price"), Decimal("0.00"), "unit_price"),
        )
        for item in line_items_data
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
        for ms in milestones_data
    ]
    if milestones:
        Milestone.objects.bulk_create(milestones)

    record_proposal_event(
        proposal,
        ProposalEvent.EventType.CREATED,
        actor=actor,
        ip_address=ip_address,
        payload={
            "reference": proposal.reference,
            "line_items_count": len(line_items),
            "milestones_count": len(milestones),
            **event_payload,
        },
    )


def generate_proposal(
    *,
    notes: str,
    client_name: str,
    client_company: str = "",
    client_email: str = "",
    currency: str = Proposal.Currency.EUR,
    lang: str = "en",
    tax_rate: Any = None,
    deposit_percent: Any = None,
    validity_days: Any = None,
    actor: str = "studio",
    client_ip: str | None = None,
) -> tuple[Proposal, str]:
    """Generate a priced proposal from call notes and persist items, milestones, and CREATED event."""
    clean_notes = (notes or "").strip()
    clean_client = (client_name or "").strip()
    if not clean_notes:
        raise MissingFieldError(
            "Call notes are required to generate a proposal.",
            details={"field": "notes"},
        )
    if not clean_client:
        raise MissingFieldError(
            "client_name is required.",
            details={"field": "client_name"},
        )

    normalized_currency = (currency or Proposal.Currency.EUR).strip().upper()
    if normalized_currency not in {
        Proposal.Currency.EUR,
        Proposal.Currency.USD,
        Proposal.Currency.XAF,
    }:
        normalized_currency = Proposal.Currency.EUR

    generated = generate_proposal_payload(
        notes=clean_notes,
        client_name=clean_client,
        client_company=(client_company or "").strip(),
        currency=normalized_currency,
        lang=(lang or "en").strip() or "en",
    )

    resolved_tax_rate = _to_decimal(
        tax_rate if tax_rate is not None else generated.get("tax_rate"),
        Decimal("20.00"),
        "tax_rate",
    )
    if resolved_tax_rate < Decimal("0.00") or resolved_tax_rate > Decimal("100.00"):
        raise ValidationError(
            "tax_rate must be between 0 and 100.",
            details={"field": "tax_rate"},
        )

    resolved_deposit_percent = _to_int(
        deposit_percent
        if deposit_percent is not None
        else generated.get("deposit_percent", 30),
        30,
        "deposit_percent",
    )
    if resolved_deposit_percent < 0 or resolved_deposit_percent > 100:
        raise ValidationError(
            "deposit_percent must be between 0 and 100.",
            details={"field": "deposit_percent"},
        )

    resolved_validity_days = _to_int(
        validity_days
        if validity_days is not None
        else generated.get("validity_days", 14),
        14,
        "validity_days",
    )
    if resolved_validity_days < 1 or resolved_validity_days > 365:
        raise ValidationError(
            "validity_days must be between 1 and 365.",
            details={"field": "validity_days"},
        )

    engine_name = str(generated.get("engine", "deterministic"))

    with transaction.atomic():
        proposal = _create_proposal_with_unique_reference(
            title=str(generated["title"])[:255],
            client_name=clean_client[:255],
            client_company=(client_company or "").strip()[:255],
            client_email=(client_email or "").strip()[:254],
            currency=normalized_currency,
            status=Proposal.Status.DRAFT,
            executive_summary=str(generated.get("executive_summary", "")),
            deliverables=list(generated.get("deliverables", [])),
            tax_rate=resolved_tax_rate,
            deposit_percent=resolved_deposit_percent,
            validity_days=resolved_validity_days,
            source_notes=clean_notes,
        )

        _clone_children_and_record_created(
            proposal,
            line_items_data=list(generated.get("line_items", [])),
            milestones_data=list(generated.get("milestones", [])),
            actor=actor,
            ip_address=client_ip,
            event_payload={
                "engine": engine_name,
                "currency": normalized_currency,
            },
        )

    hydrated = get_proposal(proposal.pk)
    logger.info(
        "proposal_generated id=%s reference=%s engine=%s",
        hydrated.id,
        hydrated.reference,
        engine_name,
    )
    return hydrated, engine_name


def duplicate_proposal(
    pk,
    *,
    actor: str = "studio",
    client_ip: str | None = None,
) -> Proposal:
    """Duplicate an existing proposal into a fresh DRAFT with cloned items/milestones and reset lifecycle."""
    with transaction.atomic():
        source = _get_locked_proposal_or_raise(pk)
        prefetch_related_objects([source], "line_items", "milestones")

        copy_suffix = " (Copy)"
        base_title = source.title.strip() or source.reference
        duplicate_title = f"{base_title[: 255 - len(copy_suffix)]}{copy_suffix}"

        duplicated = _create_proposal_with_unique_reference(
            title=duplicate_title,
            client_name=source.client_name,
            client_company=source.client_company,
            client_email=source.client_email,
            currency=source.currency,
            status=Proposal.Status.DRAFT,
            executive_summary=source.executive_summary,
            deliverables=list(source.deliverables or []),
            tax_rate=source.tax_rate,
            deposit_percent=source.deposit_percent,
            validity_days=source.validity_days,
            source_notes=source.source_notes,
        )

        line_items_data = [
            {
                "title": item.title,
                "description": item.description,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
            }
            for item in source.line_items.all()
        ]
        milestones_data = [
            {
                "title": ms.title,
                "due_offset": ms.due_offset,
                "percentage": ms.percentage,
            }
            for ms in source.milestones.all()
        ]

        _clone_children_and_record_created(
            duplicated,
            line_items_data=line_items_data,
            milestones_data=milestones_data,
            actor=actor,
            ip_address=client_ip,
            event_payload={
                "currency": duplicated.currency,
                "duplicated_from_id": str(source.id),
                "duplicated_from_reference": source.reference,
            },
        )

        record_proposal_event(
            source,
            ProposalEvent.EventType.DUPLICATED,
            actor=actor,
            ip_address=client_ip,
            payload={
                "duplicated_to_id": str(duplicated.id),
                "duplicated_to_reference": duplicated.reference,
            },
        )

    hydrated = get_proposal(duplicated.pk)
    logger.info(
        "proposal_duplicated source_id=%s source_ref=%s new_id=%s new_ref=%s",
        source.id,
        source.reference,
        hydrated.id,
        hydrated.reference,
    )
    return hydrated


def send_proposal(
    pk,
    *,
    actor: str = "studio",
    client_ip: str | None = None,
) -> Proposal:
    """Transition a DRAFT proposal to SENT (or idempotently re-log SENT) inside a locked transaction."""
    with transaction.atomic():
        proposal = _get_locked_proposal_or_raise(pk)
        assert_transition(proposal, Proposal.Status.SENT)

        previous_status = proposal.status
        now = timezone.now()
        if proposal.status == Proposal.Status.DRAFT:
            proposal.status = Proposal.Status.SENT
            proposal.sent_at = now
            proposal.version += 1
            proposal.save(update_fields=["status", "sent_at", "version", "updated_at"])

        record_proposal_event(
            proposal,
            ProposalEvent.EventType.SENT,
            actor=actor,
            ip_address=client_ip,
            payload={
                "from_status": previous_status,
                "to_status": proposal.status,
                "idempotent": previous_status == Proposal.Status.SENT,
                "version": proposal.version,
            },
        )
        prefetch_related_objects([proposal], "line_items", "milestones")

    logger.info(
        "proposal_sent id=%s reference=%s from=%s to=%s",
        proposal.id,
        proposal.reference,
        previous_status,
        proposal.status,
    )
    return proposal


def sign_proposal(
    pk,
    *,
    signer_name: str,
    signature_image: str = "",
    client_ip: str | None = None,
) -> Proposal:
    """Record binding e-signature, compute SHA-256 signature hash, and log SIGNED event."""
    clean_signer = (signer_name or "").strip()
    if not clean_signer:
        raise MissingFieldError(
            "signerName is required to sign a proposal.",
            details={"field": "signerName"},
        )
    if len(clean_signer) > 255:
        raise ValidationError(
            "signerName must not exceed 255 characters.",
            details={"field": "signerName"},
        )

    validated_image = validate_signature_image(signature_image)

    with transaction.atomic():
        proposal = _get_locked_proposal_or_raise(pk)
        assert_transition(proposal, Proposal.Status.SIGNED)
        prefetch_related_objects([proposal], "line_items", "milestones")

        previous_status = proposal.status
        signed_at = timezone.now()
        _, _, total, _ = proposal.compute_totals()
        signature_hash = compute_signature_hash(
            proposal_id=str(proposal.id),
            reference=proposal.reference,
            total=total,
            currency=proposal.currency,
            signer_name=clean_signer,
            signed_at_iso=signed_at.isoformat(),
            signed_ip=client_ip,
            signature_image=validated_image,
        )

        proposal.status = Proposal.Status.SIGNED
        proposal.signed_by_name = clean_signer
        proposal.signed_at = signed_at
        proposal.signed_ip = client_ip
        proposal.signature_image = validated_image
        proposal.signature_hash = signature_hash
        proposal.version += 1
        proposal.save(
            update_fields=[
                "status",
                "signed_by_name",
                "signed_at",
                "signed_ip",
                "signature_image",
                "signature_hash",
                "version",
                "updated_at",
            ]
        )

        record_proposal_event(
            proposal,
            ProposalEvent.EventType.SIGNED,
            actor=clean_signer,
            ip_address=client_ip,
            payload={
                "from_status": previous_status,
                "to_status": Proposal.Status.SIGNED,
                "signature_hash": signature_hash,
                "has_signature_image": bool(validated_image),
                "total": float(total),
                "currency": proposal.currency,
                "version": proposal.version,
            },
        )

    logger.info(
        "proposal_signed id=%s reference=%s signer=%s hash=%s",
        proposal.id,
        proposal.reference,
        clean_signer,
        signature_hash[:12],
    )
    return proposal


def pay_proposal_deposit(
    pk,
    *,
    actor: str = "client",
    client_ip: str | None = None,
) -> Proposal:
    """Confirm deposit payment for a SIGNED proposal atomically and log DEPOSIT_PAID event."""
    with transaction.atomic():
        proposal = _get_locked_proposal_or_raise(pk)
        assert_transition(proposal, Proposal.Status.DEPOSIT_PAID)
        prefetch_related_objects([proposal], "line_items", "milestones")

        previous_status = proposal.status
        paid_at = timezone.now()
        _, _, _, deposit_amount = proposal.compute_totals()

        proposal.status = Proposal.Status.DEPOSIT_PAID
        proposal.deposit_paid_at = paid_at
        proposal.version += 1
        proposal.save(
            update_fields=[
                "status",
                "deposit_paid_at",
                "version",
                "updated_at",
            ]
        )

        record_proposal_event(
            proposal,
            ProposalEvent.EventType.DEPOSIT_PAID,
            actor=actor,
            ip_address=client_ip,
            payload={
                "from_status": previous_status,
                "to_status": Proposal.Status.DEPOSIT_PAID,
                "deposit_percent": proposal.deposit_percent,
                "deposit_amount": float(deposit_amount),
                "currency": proposal.currency,
                "version": proposal.version,
            },
        )

    logger.info(
        "proposal_deposit_paid id=%s reference=%s amount=%s currency=%s",
        proposal.id,
        proposal.reference,
        deposit_amount,
        proposal.currency,
    )
    return proposal


LOCKED_PROPOSAL_STATUSES: frozenset[str] = frozenset(
    {Proposal.Status.SIGNED, Proposal.Status.DEPOSIT_PAID}
)
_MAX_LINE_ITEM_QUANTITY = Decimal("99999999.99")
_MAX_LINE_ITEM_UNIT_PRICE = Decimal("9999999999.99")


def _to_strict_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError(
            f"Field '{field_name}' must be an integer.",
            details={"field": field_name},
        )
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if re.fullmatch(r"[+-]?\d+", stripped):
            return int(stripped)
    raise ValidationError(
        f"Field '{field_name}' must be a valid integer.",
        details={"field": field_name},
    )


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _first_present(payload: dict[str, Any], *keys: str) -> tuple[bool, Any]:
    for key in keys:
        if key in payload:
            return True, payload[key]
    return False, None


def _validate_non_empty_str(value: Any, field_name: str, *, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(
            f"Field '{field_name}' must be a string.",
            details={"field": field_name},
        )
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(
            f"Field '{field_name}' must not be empty.",
            details={"field": field_name},
        )
    if len(cleaned) > max_length:
        raise ValidationError(
            f"Field '{field_name}' must not exceed {max_length} characters.",
            details={"field": field_name, "max_length": max_length},
        )
    return cleaned


def _validate_optional_str(
    value: Any,
    field_name: str,
    *,
    max_length: int | None = None,
) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(
            f"Field '{field_name}' must be a string.",
            details={"field": field_name},
        )
    cleaned = value.strip()
    if max_length is not None and len(cleaned) > max_length:
        raise ValidationError(
            f"Field '{field_name}' must not exceed {max_length} characters.",
            details={"field": field_name, "max_length": max_length},
        )
    return cleaned


def _parse_patch_decimal(
    value: Any,
    field_name: str,
    *,
    min_value: Decimal,
    max_value: Decimal,
) -> Decimal:
    if value is None or value == "":
        raise ValidationError(
            f"Field '{field_name}' must be a valid decimal number.",
            details={"field": field_name},
        )
    parsed = _quantize_money(_to_decimal(value, min_value, field_name))
    if parsed < min_value or parsed > max_value:
        raise ValidationError(
            f"Field '{field_name}' must be between {min_value} and {max_value}.",
            details={"field": field_name},
        )
    return parsed


def _parse_patch_line_items(raw_items: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_items, list):
        raise ValidationError(
            "Field 'line_items' must be a list of objects.",
            details={"field": "line_items"},
        )
    parsed: list[dict[str, Any]] = []
    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            raise ValidationError(
                f"line_items[{idx}] must be an object.",
                details={"field": f"line_items[{idx}]"},
            )
        title = _validate_non_empty_str(
            entry.get("title"),
            f"line_items[{idx}].title",
            max_length=255,
        )
        description = _validate_optional_str(
            entry.get("description", ""),
            f"line_items[{idx}].description",
        )
        has_qty, raw_qty = _first_present(entry, "quantity", "days")
        quantity = (
            _parse_patch_decimal(
                raw_qty,
                f"line_items[{idx}].quantity",
                min_value=Decimal("0.00"),
                max_value=_MAX_LINE_ITEM_QUANTITY,
            )
            if has_qty
            else Decimal("1.00")
        )
        has_price, raw_price = _first_present(entry, "unit_price", "unitPrice", "daily_rate", "dailyRate")
        unit_price = (
            _parse_patch_decimal(
                raw_price,
                f"line_items[{idx}].unit_price",
                min_value=Decimal("0.00"),
                max_value=_MAX_LINE_ITEM_UNIT_PRICE,
            )
            if has_price
            else Decimal("0.00")
        )
        parsed.append(
            {
                "title": title,
                "description": description,
                "quantity": quantity,
                "unit_price": unit_price,
            }
        )
    return parsed


def _parse_patch_milestones(raw_milestones: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_milestones, list) or not raw_milestones:
        raise ValidationError(
            "Field 'milestones' must be a non-empty list summing to 100%.",
            details={"field": "milestones"},
        )
    parsed: list[dict[str, Any]] = []
    total_percentage = 0
    for idx, entry in enumerate(raw_milestones):
        if not isinstance(entry, dict):
            raise ValidationError(
                f"milestones[{idx}] must be an object.",
                details={"field": f"milestones[{idx}]"},
            )
        _, raw_title = _first_present(entry, "title", "label")
        title = _validate_non_empty_str(
            raw_title,
            f"milestones[{idx}].title",
            max_length=255,
        )
        _, raw_due = _first_present(entry, "due_offset", "dueOffset", "due_trigger")
        due_offset = _validate_optional_str(
            raw_due if raw_due is not None else "",
            f"milestones[{idx}].due_offset",
            max_length=120,
        )
        percentage = _to_strict_int(entry.get("percentage"), f"milestones[{idx}].percentage")
        if percentage < 0 or percentage > 100:
            raise ValidationError(
                f"milestones[{idx}].percentage must be between 0 and 100.",
                details={"field": f"milestones[{idx}].percentage"},
            )
        total_percentage += percentage
        parsed.append(
            {
                "title": title,
                "due_offset": due_offset,
                "percentage": percentage,
            }
        )

    if total_percentage != 100:
        raise ValidationError(
            f"Milestones percentages must sum to 100% (got {total_percentage}%).",
            details={"field": "milestones", "total_percentage": total_percentage},
        )
    return parsed


def _apply_patch_metadata(proposal: Proposal, payload: dict[str, Any]) -> list[str]:
    """Validate and apply metadata field updates onto `proposal`, returning modified field names."""
    update_fields: list[str] = []

    if "title" in payload:
        proposal.title = _validate_non_empty_str(payload["title"], "title", max_length=255)
        update_fields.append("title")

    has_client_name, raw_client_name = _first_present(payload, "client_name", "clientName")
    if has_client_name:
        proposal.client_name = _validate_non_empty_str(
            raw_client_name, "client_name", max_length=255
        )
        update_fields.append("client_name")

    has_company, raw_company = _first_present(payload, "client_company", "clientCompany")
    if has_company:
        proposal.client_company = _validate_optional_str(
            raw_company, "client_company", max_length=255
        )
        update_fields.append("client_company")

    has_email, raw_email = _first_present(payload, "client_email", "clientEmail")
    if has_email:
        email_str = _validate_optional_str(raw_email, "client_email", max_length=254)
        if email_str:
            try:
                validate_email(email_str)
            except DjangoValidationError as exc:
                raise ValidationError(
                    "Field 'client_email' must be a valid email address.",
                    details={"field": "client_email"},
                ) from exc
        proposal.client_email = email_str
        update_fields.append("client_email")

    if "currency" in payload:
        raw_currency = _validate_non_empty_str(payload["currency"], "currency", max_length=8).upper()
        if raw_currency not in Proposal.Currency.values:
            raise ValidationError(
                f"Unsupported currency '{raw_currency}'. Allowed: {', '.join(Proposal.Currency.values)}.",
                details={"field": "currency", "allowed": list(Proposal.Currency.values)},
            )
        proposal.currency = raw_currency
        update_fields.append("currency")

    has_summary, raw_summary = _first_present(payload, "executive_summary", "executiveSummary")
    if has_summary:
        proposal.executive_summary = _validate_optional_str(raw_summary, "executive_summary")
        update_fields.append("executive_summary")

    if "deliverables" in payload:
        raw_deliverables = payload["deliverables"]
        if not isinstance(raw_deliverables, list):
            raise ValidationError(
                "Field 'deliverables' must be a list of strings.",
                details={"field": "deliverables"},
            )
        cleaned_deliverables: list[str] = []
        for idx, item in enumerate(raw_deliverables):
            if not isinstance(item, str):
                raise ValidationError(
                    f"deliverables[{idx}] must be a string.",
                    details={"field": f"deliverables[{idx}]"},
                )
            stripped = item.strip()
            if stripped:
                cleaned_deliverables.append(stripped)
        proposal.deliverables = cleaned_deliverables
        update_fields.append("deliverables")

    has_tax, raw_tax = _first_present(payload, "tax_rate", "taxRate")
    if has_tax:
        proposal.tax_rate = _parse_patch_decimal(
            raw_tax,
            "tax_rate",
            min_value=Decimal("0.00"),
            max_value=Decimal("100.00"),
        )
        update_fields.append("tax_rate")

    has_deposit, raw_deposit = _first_present(
        payload, "deposit_percent", "depositPercent", "deposit_percentage"
    )
    if has_deposit:
        deposit_val = _to_strict_int(raw_deposit, "deposit_percent")
        if deposit_val < 0 or deposit_val > 100:
            raise ValidationError(
                "deposit_percent must be between 0 and 100.",
                details={"field": "deposit_percent"},
            )
        proposal.deposit_percent = deposit_val
        update_fields.append("deposit_percent")

    has_validity, raw_validity = _first_present(payload, "validity_days", "validityDays")
    if has_validity:
        validity_val = _to_strict_int(raw_validity, "validity_days")
        if validity_val < 1 or validity_val > 365:
            raise ValidationError(
                "validity_days must be between 1 and 365.",
                details={"field": "validity_days"},
            )
        proposal.validity_days = validity_val
        update_fields.append("validity_days")

    has_notes, raw_notes = _first_present(payload, "source_notes", "sourceNotes", "notes")
    if has_notes:
        proposal.source_notes = _validate_optional_str(raw_notes, "source_notes")
        update_fields.append("source_notes")

    return update_fields


def update_proposal(
    pk,
    payload: dict[str, Any],
    *,
    expected_version: Any = None,
    actor: str = "studio",
    client_ip: str | None = None,
) -> Proposal:
    """Live-edit proposal metadata, line_items, and milestones with optimistic locking and post-signature guard."""
    if not isinstance(payload, dict):
        raise ValidationError("Update payload must be a JSON object.")
    if "status" in payload:
        raise ValidationError(
            "Field 'status' cannot be modified via PATCH; use lifecycle endpoints.",
            details={"field": "status"},
        )

    has_expected_in_payload, payload_expected = _first_present(
        payload, "expected_version", "expectedVersion"
    )
    raw_expected_version = (
        expected_version
        if expected_version is not None
        else (payload_expected if has_expected_in_payload else None)
    )
    parsed_expected_version: int | None = None
    if raw_expected_version is not None:
        parsed_expected_version = _to_strict_int(raw_expected_version, "expected_version")
        if parsed_expected_version < 1:
            raise ValidationError(
                "expected_version must be at least 1.",
                details={"field": "expected_version"},
            )

    has_line_items, raw_line_items = _first_present(payload, "line_items", "lineItems")
    parsed_line_items = _parse_patch_line_items(raw_line_items) if has_line_items else None

    has_milestones = "milestones" in payload
    parsed_milestones = (
        _parse_patch_milestones(payload["milestones"]) if has_milestones else None
    )

    with transaction.atomic():
        proposal = _get_locked_proposal_or_raise(pk)
        if proposal.status in LOCKED_PROPOSAL_STATUSES:
            raise ProposalLockedError(
                f"Proposal '{proposal.reference}' is '{proposal.status}' and locked against edits.",
                details={"proposal_id": str(proposal.id), "status": proposal.status},
            )

        if parsed_expected_version is not None and parsed_expected_version != proposal.version:
            raise VersionConflictError(
                f"Version conflict: expected {parsed_expected_version}, current version is {proposal.version}.",
                details={
                    "expected_version": parsed_expected_version,
                    "current_version": proposal.version,
                },
            )

        changed_fields = _apply_patch_metadata(proposal, payload)

        if parsed_line_items is not None:
            proposal.line_items.all().delete()
            if parsed_line_items:
                LineItem.objects.bulk_create(
                    [
                        LineItem(
                            proposal=proposal,
                            title=item["title"],
                            description=item["description"],
                            quantity=item["quantity"],
                            unit_price=item["unit_price"],
                        )
                        for item in parsed_line_items
                    ]
                )
            changed_fields.append("line_items")

        if parsed_milestones is not None:
            proposal.milestones.all().delete()
            Milestone.objects.bulk_create(
                [
                    Milestone(
                        proposal=proposal,
                        title=ms["title"],
                        due_offset=ms["due_offset"],
                        percentage=ms["percentage"],
                    )
                    for ms in parsed_milestones
                ]
            )
            changed_fields.append("milestones")

        if not changed_fields:
            raise ValidationError(
                "At least one updatable field must be provided for PATCH.",
                details={"field": "payload"},
            )

        previous_version = proposal.version
        proposal.version += 1
        save_fields = sorted(
            set(changed_fields) - {"line_items", "milestones"}
        ) + ["version", "updated_at"]
        proposal.save(update_fields=save_fields)

        hydrated = get_proposal(proposal.pk)
        subtotal, _, total, _ = hydrated.compute_totals()
        event_payload: dict[str, Any] = {
            "updated_fields": sorted(changed_fields),
            "previous_version": previous_version,
            "version": proposal.version,
            "subtotal": float(subtotal),
            "total": float(total),
        }
        if parsed_line_items is not None:
            event_payload["line_items_count"] = len(parsed_line_items)
        if parsed_milestones is not None:
            event_payload["milestones_count"] = len(parsed_milestones)

        record_proposal_event(
            proposal,
            ProposalEvent.EventType.UPDATED,
            actor=actor,
            ip_address=client_ip,
            payload=event_payload,
        )
        hydrated._events_count = int(getattr(hydrated, "_events_count", 0) or 0) + 1

    logger.info(
        "proposal_updated id=%s reference=%s version=%s fields=%s",
        hydrated.id,
        hydrated.reference,
        hydrated.version,
        ",".join(sorted(changed_fields)),
    )
    return hydrated


def get_public_proposal(
    token: str,
    *,
    track_view: bool = True,
    client_ip: str | None = None,
) -> Proposal:
    """Resolve a signed public portal token, atomically increment view_count, and log VIEWED."""
    proposal_id = verify_public_token(token)

    if not track_view:
        return get_proposal(proposal_id)

    with transaction.atomic():
        now = timezone.now()
        updated = Proposal.objects.filter(pk=proposal_id).update(
            view_count=F("view_count") + 1,
            last_viewed_at=now,
        )
        if updated == 0:
            raise ProposalNotFoundError(
                f"Proposal '{proposal_id}' was not found.",
                details={"proposal_id": str(proposal_id)},
            )

        hydrated = get_proposal(proposal_id)
        record_proposal_event(
            hydrated,
            ProposalEvent.EventType.VIEWED,
            actor="client",
            ip_address=client_ip,
            payload={
                "channel": "public_portal",
                "view_count": hydrated.view_count,
            },
        )
        hydrated._events_count = int(getattr(hydrated, "_events_count", 0) or 0) + 1

    logger.info(
        "proposal_public_viewed id=%s reference=%s view_count=%s",
        hydrated.id,
        hydrated.reference,
        hydrated.view_count,
    )
    return hydrated


def sign_public_proposal(
    token: str,
    *,
    signer_name: str,
    signature_image: str = "",
    client_ip: str | None = None,
) -> Proposal:
    """Verify a signed public portal token and record the binding client e-signature."""
    proposal_id = verify_public_token(token)
    return sign_proposal(
        proposal_id,
        signer_name=signer_name,
        signature_image=signature_image,
        client_ip=client_ip,
    )


def pay_public_proposal_deposit(
    token: str,
    *,
    client_ip: str | None = None,
) -> Proposal:
    """Verify a signed public portal token and confirm the client's deposit payment."""
    proposal_id = verify_public_token(token)
    return pay_proposal_deposit(
        proposal_id,
        actor="client",
        client_ip=client_ip,
    )


def generate_proposal_follow_up(
    pk,
    *,
    tone: str = "consultative",
    lang: str = "en",
    custom_context: str = "",
    public_url: str = "",
    actor: str = "studio",
    client_ip: str | None = None,
) -> tuple[Proposal, dict[str, Any]]:
    """Generate a 3-tone FR/EN follow-up message and append a FOLLOW_UP audit event."""
    normalized_tone = (tone or "").strip().lower() or "consultative"
    if normalized_tone not in FOLLOW_UP_TONES:
        raise ValidationError(
            f"Unsupported follow-up tone '{tone}'. Allowed: {', '.join(FOLLOW_UP_TONES)}.",
            details={"field": "tone", "allowed": list(FOLLOW_UP_TONES)},
        )

    raw_lang = (lang or "").strip().lower() or "en"
    if raw_lang in FOLLOW_UP_LANGS:
        normalized_lang = raw_lang
    elif raw_lang.startswith("fr-") or raw_lang.startswith("fr_"):
        normalized_lang = "fr"
    elif raw_lang.startswith("en-") or raw_lang.startswith("en_"):
        normalized_lang = "en"
    else:
        raise ValidationError(
            f"Unsupported language '{lang}'. Allowed: {', '.join(FOLLOW_UP_LANGS)}.",
            details={"field": "lang", "allowed": list(FOLLOW_UP_LANGS)},
        )

    clean_context = (custom_context or "").strip()
    if len(clean_context) > 2000:
        raise ValidationError(
            "customContext must not exceed 2000 characters.",
            details={"field": "customContext"},
        )

    clean_url = (public_url or "").strip()
    if clean_url:
        if len(clean_url) > 512 or not (
            clean_url.startswith("https://")
            or clean_url.startswith("http://")
            or clean_url.startswith("/")
        ):
            raise ValidationError(
                "publicUrl must be an http(s) URL or relative path within 512 characters.",
                details={"field": "publicUrl"},
            )

    with transaction.atomic():
        proposal = _get_locked_proposal_or_raise(pk)
        prefetch_related_objects([proposal], "line_items", "milestones")

        follow_up = generate_follow_up_payload(
            proposal,
            tone=normalized_tone,
            lang=normalized_lang,
            custom_context=clean_context,
            public_url=clean_url,
        )

        record_proposal_event(
            proposal,
            ProposalEvent.EventType.FOLLOW_UP,
            actor=actor,
            ip_address=client_ip,
            payload={
                "tone": follow_up["tone"],
                "lang": follow_up["lang"],
                "subject": follow_up["subject"],
                "engine": follow_up["engine"],
                "status": proposal.status,
                "has_custom_context": bool(clean_context),
            },
        )
        hydrated = get_proposal(proposal.pk)

    logger.info(
        "proposal_follow_up_generated id=%s reference=%s tone=%s lang=%s engine=%s",
        hydrated.id,
        hydrated.reference,
        follow_up["tone"],
        follow_up["lang"],
        follow_up["engine"],
    )
    return hydrated, follow_up
