from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.db import models
from django.db.models import Q


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Proposal(models.Model):
    class Currency(models.TextChoices):
        EUR = "EUR", "EUR"
        USD = "USD", "USD"
        XAF = "XAF", "XAF"

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SENT = "SENT", "Sent"
        SIGNED = "SIGNED", "Signed"
        DEPOSIT_PAID = "DEPOSIT_PAID", "Deposit Paid"

    # Backwards-compatible aliases
    CURRENCY_EUR = Currency.EUR
    CURRENCY_USD = Currency.USD
    CURRENCY_XAF = Currency.XAF
    CURRENCY_CHOICES = Currency.choices

    STATUS_DRAFT = Status.DRAFT
    STATUS_SENT = Status.SENT
    STATUS_SIGNED = Status.SIGNED
    STATUS_DEPOSIT_PAID = Status.DEPOSIT_PAID
    STATUS_CHOICES = Status.choices

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=255)
    client_name = models.CharField(max_length=255)
    client_company = models.CharField(max_length=255, blank=True, default="")
    client_email = models.EmailField(blank=True, default="")
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.EUR,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    executive_summary = models.TextField(blank=True, default="")
    deliverables = models.JSONField(default=list, blank=True)
    tax_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
    )
    deposit_percent = models.IntegerField(default=30)
    validity_days = models.IntegerField(default=14)
    source_notes = models.TextField(blank=True, default="")

    # Lifecycle, e-signature & audit fields
    sent_at = models.DateTimeField(null=True, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_by_name = models.CharField(max_length=255, blank=True, default="")
    signed_ip = models.GenericIPAddressField(null=True, blank=True)
    signature_image = models.TextField(blank=True, default="")
    signature_hash = models.CharField(max_length=64, blank=True, default="")
    deposit_paid_at = models.DateTimeField(null=True, blank=True)
    view_count = models.PositiveIntegerField(default=0)
    last_viewed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="idx_proposal_status_created",
            ),
            models.Index(
                fields=["currency"],
                name="idx_proposal_currency",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(tax_rate__gte=Decimal("0.00"), tax_rate__lte=Decimal("100.00")),
                name="proposal_tax_rate_range",
            ),
            models.CheckConstraint(
                condition=Q(deposit_percent__gte=0, deposit_percent__lte=100),
                name="proposal_deposit_percent_range",
            ),
            models.CheckConstraint(
                condition=Q(validity_days__gte=1, validity_days__lte=365),
                name="proposal_validity_days_range",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="proposal_version_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.reference} — {self.title}"

    @property
    def expires_at(self):
        if not self.created_at:
            return None
        return self.created_at + timedelta(days=self.validity_days)

    def compute_totals(self) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        items = list(self.line_items.all())
        subtotal = _quantize(
            sum((item.quantity * item.unit_price for item in items), Decimal("0.00"))
        )
        tax = _quantize(subtotal * self.tax_rate / Decimal("100"))
        total = _quantize(subtotal + tax)
        deposit_amount = _quantize(total * Decimal(self.deposit_percent) / Decimal("100"))
        return subtotal, tax, total, deposit_amount

    def _base_serialized_dict(self) -> dict:
        subtotal, tax, total, deposit_amount = self.compute_totals()
        expires = self.expires_at
        return {
            "id": str(self.id),
            "reference": self.reference,
            "title": self.title,
            "client_name": self.client_name,
            "client_company": self.client_company,
            "client_email": self.client_email,
            "currency": self.currency,
            "status": self.status,
            "executive_summary": self.executive_summary,
            "deliverables": list(self.deliverables or []),
            "tax_rate": float(self.tax_rate),
            "deposit_percent": self.deposit_percent,
            "validity_days": self.validity_days,
            "sent_at": self.sent_at.isoformat() if self.sent_at else None,
            "signed_at": self.signed_at.isoformat() if self.signed_at else None,
            "signed_by_name": self.signed_by_name,
            "signature_image": self.signature_image,
            "signature_hash": self.signature_hash,
            "deposit_paid_at": self.deposit_paid_at.isoformat() if self.deposit_paid_at else None,
            "view_count": self.view_count,
            "last_viewed_at": self.last_viewed_at.isoformat() if self.last_viewed_at else None,
            "version": self.version,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "expires_at": expires.isoformat() if expires else None,
            "line_items": [item.to_dict() for item in self.line_items.all()],
            "milestones": [milestone.to_dict(total) for milestone in self.milestones.all()],
            "subtotal": float(subtotal),
            "tax": float(tax),
            "total": float(total),
            "deposit_amount": float(deposit_amount),
        }

    def _resolve_events_count(self) -> int:
        prefetched = getattr(self, "_prefetched_objects_cache", None)
        if prefetched and "events" in prefetched:
            return len(prefetched["events"])
        annotated = getattr(self, "_events_count", None)
        if annotated is not None:
            return int(annotated)
        return self.events.count()

    def to_dict(self) -> dict:
        from proposals.tokens import make_public_token

        data = self._base_serialized_dict()
        data["source_notes"] = self.source_notes
        data["signed_ip"] = self.signed_ip
        data["public_token"] = make_public_token(self.id)
        data["events_count"] = self._resolve_events_count()
        return data

    def to_public_dict(self) -> dict:
        """Client-facing projection that strips internal discovery notes and signer IP."""
        return self._base_serialized_dict()


class LineItem(models.Model):
    proposal = models.ForeignKey(
        Proposal,
        on_delete=models.CASCADE,
        related_name="line_items",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1.00"))
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=Decimal("0.00")),
                name="lineitem_quantity_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=Decimal("0.00")),
                name="lineitem_unit_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.quantity} x {self.unit_price})"

    def to_dict(self) -> dict:
        line_total = _quantize(self.quantity * self.unit_price)
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "quantity": float(self.quantity),
            "unit_price": float(self.unit_price),
            "line_total": float(line_total),
        }


class Milestone(models.Model):
    proposal = models.ForeignKey(
        Proposal,
        on_delete=models.CASCADE,
        related_name="milestones",
    )
    title = models.CharField(max_length=255)
    due_offset = models.CharField(max_length=120, blank=True, default="")
    percentage = models.IntegerField(default=30)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(percentage__gte=0, percentage__lte=100),
                name="milestone_percentage_range",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.percentage}%)"

    def to_dict(self, total_amount: Decimal | None = None) -> dict:
        amount = None
        if total_amount is not None:
            amount = float(
                _quantize(total_amount * Decimal(self.percentage) / Decimal("100"))
            )
        return {
            "id": self.id,
            "title": self.title,
            "due_offset": self.due_offset,
            "percentage": self.percentage,
            "amount": amount,
        }


class ProposalEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValueError("ProposalEvent records are immutable and cannot be updated.")


class ProposalEvent(models.Model):
    """Append-only immutable audit log entry for every proposal lifecycle event."""

    class EventType(models.TextChoices):
        CREATED = "CREATED", "Created"
        UPDATED = "UPDATED", "Updated"
        SENT = "SENT", "Sent"
        VIEWED = "VIEWED", "Viewed"
        SIGNED = "SIGNED", "Signed"
        DEPOSIT_PAID = "DEPOSIT_PAID", "Deposit Paid"
        DUPLICATED = "DUPLICATED", "Duplicated"
        FOLLOW_UP = "FOLLOW_UP", "Follow-Up Sent"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    proposal = models.ForeignKey(
        Proposal,
        on_delete=models.CASCADE,
        related_name="events",
    )
    event_type = models.CharField(max_length=32, choices=EventType.choices)
    actor = models.CharField(max_length=255, blank=True, default="system")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ProposalEventQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["proposal", "-created_at"],
                name="idx_event_proposal_created",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.proposal.reference} [{self.event_type}] by {self.actor}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("ProposalEvent records are immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("ProposalEvent records are immutable and cannot be deleted directly.")

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "proposal_id": str(self.proposal_id),
            "event_type": self.event_type,
            "actor": self.actor,
            "ip_address": self.ip_address,
            "payload": dict(self.payload or {}),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
