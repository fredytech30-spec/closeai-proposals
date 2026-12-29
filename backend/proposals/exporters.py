from __future__ import annotations

import csv
import io
import re
from typing import Any, Iterable

from django.utils import timezone

from proposals.models import Proposal

CSV_UTF8_BOM = "\ufeff"
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")

PROPOSAL_CSV_HEADERS = [
    "reference",
    "title",
    "status",
    "currency",
    "client_name",
    "client_company",
    "client_email",
    "line_items_count",
    "subtotal",
    "tax_rate_percent",
    "tax_amount",
    "total_amount",
    "deposit_percent",
    "deposit_amount",
    "validity_days",
    "created_at",
    "sent_at",
    "signed_at",
    "signed_by_name",
    "deposit_paid_at",
    "expires_at",
    "view_count",
    "version",
    "signature_hash",
]


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula/DDE injection payloads in CSV text cells."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""

    stripped_left = text.lstrip(" ")
    if text[0] in CSV_FORMULA_PREFIXES or (
        stripped_left and stripped_left[0] in CSV_FORMULA_PREFIXES
    ):
        return f"'{text}"
    return text


def build_proposals_csv_filename(
    *,
    statuses: list[str] | None = None,
    currencies: list[str] | None = None,
) -> str:
    """Build a safe, deterministic attachment filename reflecting active CSV export filters."""
    parts = ["closeai-proposals"]
    for group in (currencies, statuses):
        if group:
            slug = "-".join(
                re.sub(r"[^a-z0-9]+", "-", token.strip().lower()).strip("-")
                for token in group
                if token and token.strip()
            )
            if slug:
                parts.append(slug)
    if len(parts) == 1:
        parts.append("all")
    parts.append(timezone.localdate().isoformat())
    return f"{'-'.join(parts)}.csv"


def _format_iso(dt) -> str:
    return dt.isoformat() if dt else ""


def export_proposals_csv(
    proposals: Iterable[Proposal],
    *,
    include_bom: bool = True,
) -> str:
    """Serialize proposals into a UTF-8 BOM accounting CSV protected against formula injection."""
    buffer = io.StringIO(newline="")
    if include_bom:
        buffer.write(CSV_UTF8_BOM)

    writer = csv.writer(buffer, dialect="excel", lineterminator="\r\n")
    writer.writerow(PROPOSAL_CSV_HEADERS)

    for proposal in proposals:
        line_items = list(proposal.line_items.all())
        subtotal, tax, total, deposit_amount = proposal.compute_totals()
        expires = proposal.expires_at

        writer.writerow(
            [
                sanitize_csv_cell(proposal.reference),
                sanitize_csv_cell(proposal.title),
                sanitize_csv_cell(proposal.status),
                sanitize_csv_cell(proposal.currency),
                sanitize_csv_cell(proposal.client_name),
                sanitize_csv_cell(proposal.client_company),
                sanitize_csv_cell(proposal.client_email),
                str(len(line_items)),
                f"{subtotal:.2f}",
                f"{proposal.tax_rate:.2f}",
                f"{tax:.2f}",
                f"{total:.2f}",
                str(proposal.deposit_percent),
                f"{deposit_amount:.2f}",
                str(proposal.validity_days),
                sanitize_csv_cell(_format_iso(proposal.created_at)),
                sanitize_csv_cell(_format_iso(proposal.sent_at)),
                sanitize_csv_cell(_format_iso(proposal.signed_at)),
                sanitize_csv_cell(proposal.signed_by_name),
                sanitize_csv_cell(_format_iso(proposal.deposit_paid_at)),
                sanitize_csv_cell(_format_iso(expires)),
                str(proposal.view_count),
                str(proposal.version),
                sanitize_csv_cell(proposal.signature_hash),
            ]
        )

    return buffer.getvalue()
