from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.db import models


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class Proposal(models.Model):
    CURRENCY_EUR = "EUR"
    CURRENCY_USD = "USD"
    CURRENCY_XAF = "XAF"
    CURRENCY_CHOICES = [
        (CURRENCY_EUR, "EUR"),
        (CURRENCY_USD, "USD"),
        (CURRENCY_XAF, "XAF"),
    ]

    STATUS_DRAFT = "DRAFT"
    STATUS_SENT = "SENT"
    STATUS_SIGNED = "SIGNED"
    STATUS_DEPOSIT_PAID = "DEPOSIT_PAID"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Draft"),
        (STATUS_SENT, "Sent"),
        (STATUS_SIGNED, "Signed"),
        (STATUS_DEPOSIT_PAID, "Deposit Paid"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=32, unique=True)
    title = models.CharField(max_length=255)
    client_name = models.CharField(max_length=255)
    client_company = models.CharField(max_length=255, blank=True, default="")
    client_email = models.EmailField(blank=True, default="")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default=CURRENCY_EUR)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    executive_summary = models.TextField(blank=True, default="")
    deliverables = models.JSONField(default=list, blank=True)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("20.00"))
    deposit_percent = models.IntegerField(default=30)
    validity_days = models.IntegerField(default=14)
    source_notes = models.TextField(blank=True, default="")
    signed_at = models.DateTimeField(null=True, blank=True)
    signed_by_name = models.CharField(max_length=255, blank=True, default="")
    deposit_paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} — {self.title}"

    def compute_totals(self) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        items = list(self.line_items.all())
        subtotal = _quantize(
            sum((item.quantity * item.unit_price for item in items), Decimal("0.00"))
        )
        tax = _quantize(subtotal * self.tax_rate / Decimal("100"))
        total = _quantize(subtotal + tax)
        deposit_amount = _quantize(total * Decimal(self.deposit_percent) / Decimal("100"))
        return subtotal, tax, total, deposit_amount

    def to_dict(self) -> dict:
        subtotal, tax, total, deposit_amount = self.compute_totals()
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
            "source_notes": self.source_notes,
            "signed_at": self.signed_at.isoformat() if self.signed_at else None,
            "signed_by_name": self.signed_by_name,
            "deposit_paid_at": self.deposit_paid_at.isoformat() if self.deposit_paid_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "line_items": [item.to_dict() for item in self.line_items.all()],
            "milestones": [milestone.to_dict(total) for milestone in self.milestones.all()],
            "subtotal": float(subtotal),
            "tax": float(tax),
            "total": float(total),
            "deposit_amount": float(deposit_amount),
        }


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
