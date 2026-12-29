from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
import json
import os
import re
import secrets
import urllib.error
import urllib.request

from django.utils import timezone

from proposals.models import LineItem, Milestone, Proposal

DEFAULT_BUDGETS = {
    "EUR": Decimal("12000.00"),
    "USD": Decimal("14000.00"),
    "XAF": Decimal("6500000.00"),
}

CURRENCY_TAX_DEFAULTS = {
    "EUR": Decimal("20.00"),
    "USD": Decimal("0.00"),
    "XAF": Decimal("19.25"),
}


def generate_reference(*, attempt: int = 0, max_attempts: int = 8) -> str:
    """Generate a unique proposal reference (`CL-YYYY-NNN` or `CL-YYYY-NNN-XXXX` on contention)."""
    year = timezone.now().year
    prefix = f"CL-{year}-"
    seq_pattern = re.compile(rf"^{re.escape(prefix)}(\d+)(?:-[A-Z0-9]+)?$")

    existing = set(
        Proposal.objects.filter(reference__startswith=prefix).values_list("reference", flat=True)
    )
    max_seq = 0
    for ref in existing:
        match = seq_pattern.match(ref)
        if match:
            max_seq = max(max_seq, int(match.group(1)))

    base_seq = max_seq + 1
    if attempt == 0:
        candidate = f"{prefix}{base_seq:03d}"
        if candidate not in existing and len(candidate) <= 32:
            return candidate

    for offset in range(max(1, max_attempts)):
        seq = base_seq + offset
        suffix = secrets.token_hex(2).upper()
        candidate = f"{prefix}{seq:03d}-{suffix}"[:32]
        if candidate not in existing:
            return candidate

    # Final fallback within max_length=32
    return f"{prefix}{secrets.token_hex(5).upper()}"[:32]


def _extract_budget(notes: str, currency: str) -> Decimal:
    """Extract a target budget from raw call notes, falling back to currency defaults."""
    patterns = [
        r"(?:budget|target|around|approx\.?|~|€|\$|usd|eur|xaf|fcfa)?\s*(\d{1,3}(?:[\s,._]\d{3})+|\d+(?:\.\d+)?)\s*(k|K|m|M)?\s*(€|\$|eur|usd|xaf|fcfa)?",
    ]
    best_amount: Decimal | None = None

    for pattern in patterns:
        for match in re.finditer(pattern, notes, flags=re.IGNORECASE):
            raw_num, suffix, unit = match.group(1), match.group(2), match.group(3)
            # Only accept numbers that have a currency/budget signal or multiplier
            context_start = max(0, match.start() - 18)
            context = notes[context_start:match.end() + 8].lower()
            has_signal = bool(
                suffix
                or unit
                or any(
                    token in context
                    for token in ("budget", "price", "cost", "fee", "€", "$", "eur", "usd", "xaf", "fcfa", "tarif", "devis")
                )
            )
            if not has_signal:
                continue

            cleaned = re.sub(r"[\s,_]", "", raw_num)
            try:
                value = Decimal(cleaned)
            except Exception:
                continue

            if suffix and suffix.lower() == "k":
                value *= Decimal("1000")
            elif suffix and suffix.lower() == "m":
                value *= Decimal("1000000")

            if value >= Decimal("500"):
                best_amount = value
                break
        if best_amount is not None:
            break

    return best_amount if best_amount is not None else DEFAULT_BUDGETS.get(currency, Decimal("12000.00"))


def _extract_deliverables(notes: str, is_fr: bool) -> list[str]:
    """Pull bullet points or infer deliverables from keywords in the call notes."""
    bullets: list[str] = []
    for line in notes.splitlines():
        stripped = line.strip()
        if re.match(r"^[-*•]\s+", stripped):
            cleaned = re.sub(r"^[-*•]\s+", "", stripped).strip()
            if len(cleaned) >= 4:
                bullets.append(cleaned[0].upper() + cleaned[1:])

    if len(bullets) >= 3:
        return bullets[:6]

    lower = notes.lower()
    inferred: list[str] = list(bullets)

    keyword_map = [
        (
            ("ai", "llm", "gpt", "agent", "copilot", "rag", "automation"),
            "Intégration IA & automatisation des workflows métier"
            if is_fr
            else "AI workflow integration & automated document/agent pipeline",
        ),
        (
            ("dashboard", "analytics", "reporting", "kpi", "metrics"),
            "Tableau de bord décisionnel temps réel & reporting KPI"
            if is_fr
            else "Real-time analytics dashboard & executive KPI reporting",
        ),
        (
            ("stripe", "payment", "billing", "invoice", "checkout", "deposit"),
            "Module de facturation, paiements en ligne & suivi d'acompte"
            if is_fr
            else "Automated invoicing, online checkout & deposit tracking",
        ),
        (
            ("mobile", "ios", "android", "responsive"),
            "Interface responsive optimisée desktop & mobile"
            if is_fr
            else "Responsive web & mobile-ready user experience",
        ),
        (
            ("api", "crm", "erp", "webhook", "integration", "sync"),
            "API REST documentée & connecteurs CRM/outils existants"
            if is_fr
            else "Documented REST API & third-party CRM/webhook integrations",
        ),
        (
            ("auth", "sso", "rbac", "security", "role", "admin"),
            "Authentification sécurisée, gestion des rôles & journal d'audit"
            if is_fr
            else "Role-based access control, security hardening & audit logs",
        ),
    ]

    for keywords, label in keyword_map:
        if any(k in lower for k in keywords) and label not in inferred:
            inferred.append(label)

    defaults = (
        [
            "Atelier de cadrage, architecture technique & maquettes UX",
            "Développement full-stack de la plateforme applicative",
            "Tests automatisés, recette QA & mise en production sécurisée",
            "Documentation technique, formation équipe & support post-lancement",
        ]
        if is_fr
        else [
            "Discovery workshop, technical architecture & UX wireframes",
            "Full-stack application build & core business logic",
            "Automated QA testing, staging validation & production deployment",
            "Technical documentation, team handover & 14-day launch support",
        ]
    )

    for item in defaults:
        if len(inferred) >= 4:
            break
        if item not in inferred:
            inferred.append(item)

    return inferred[:6]


def _infer_title(notes: str, client_company: str, client_name: str, is_fr: bool) -> str:
    lower = notes.lower()
    target = client_company.strip() or client_name.strip() or ("Client" if not is_fr else "Votre Organisation")

    if any(k in lower for k in ("ai", "llm", "copilot", "agent", "rag")):
        base = "Plateforme d'Automatisation IA & Copilot Métier" if is_fr else "AI Copilot & Workflow Automation Platform"
    elif any(k in lower for k in ("ecommerce", "e-commerce", "shop", "store", "checkout")):
        base = "Refonte E-Commerce & Tunnel de Conversion" if is_fr else "E-Commerce Platform & Conversion Engine"
    elif any(k in lower for k in ("crm", "portal", "onboarding", "saas", "dashboard")):
        base = "Portail Client SaaS & Tableau de Bord Opérationnel" if is_fr else "Client Portal & Operational SaaS Platform"
    elif any(k in lower for k in ("mobile", "ios", "android")):
        base = "Application Mobile & API Backend" if is_fr else "Mobile Application & Cloud Backend"
    else:
        base = "Conception & Développement Applicatif Sur-Mesure" if is_fr else "Custom Software Architecture & Delivery"

    return f"{base} — {target}"


def _build_line_items(budget: Decimal, is_fr: bool) -> list[dict]:
    """Split target budget into 4 crisp, realistic line items summing cleanly to the target."""
    splits = [
        (
            Decimal("0.15"),
            "Cadrage, Architecture & Design UX/UI" if is_fr else "Discovery, Architecture & UX/UI Design",
            "Ateliers produit, spécifications techniques, maquettes haute-fidélité et schéma de données."
            if is_fr
            else "Product workshops, technical blueprint, high-fidelity UI screens, and data schema.",
        ),
        (
            Decimal("0.45"),
            "Développement Core & Intégrations API" if is_fr else "Core Application Engineering & API Layer",
            "Développement frontend & backend, logique métier, sécurité et intégrations tierces."
            if is_fr
            else "Frontend & backend implementation, core domain workflows, auth, and API integrations.",
        ),
        (
            Decimal("0.25"),
            "Automatisation IA & Tableau de Bord Analytique" if is_fr else "AI Automation & Analytics Module",
            "Pipelines intelligents, tableaux de bord KPI et exports temps réel."
            if is_fr
            else "Intelligent workflow automation, executive dashboards, and real-time reporting.",
        ),
        (
            Decimal("0.15"),
            "Tests QA, Déploiement Cloud & Formation" if is_fr else "QA Testing, Cloud Deployment & Handover",
            "Tests automatisés, mise en production CI/CD, documentation et accompagnement équipe."
            if is_fr
            else "Automated test suite, production deployment, documentation, and team onboarding.",
        ),
    ]

    items: list[dict] = []
    allocated = Decimal("0.00")
    for idx, (ratio, title, desc) in enumerate(splits):
        if idx < len(splits) - 1:
            amount = (budget * ratio).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            allocated += amount
        else:
            amount = max(Decimal("0.00"), budget - allocated).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        items.append(
            {
                "title": title,
                "description": desc,
                "quantity": 1,
                "unit_price": float(amount),
            }
        )
    return items


def _build_milestones(is_fr: bool) -> list[dict]:
    if is_fr:
        return [
            {"title": "Acompte de démarrage & validation du cadrage", "due_offset": "À la signature", "percentage": 30},
            {"title": "Livraison version bêta & validation recette", "due_offset": "Semaine 3", "percentage": 40},
            {"title": "Mise en production & transfert complet", "due_offset": "Livraison finale", "percentage": 30},
        ]
    return [
        {"title": "Project kickoff & architecture sign-off", "due_offset": "Upon signature", "percentage": 30},
        {"title": "Staging beta delivery & QA milestone", "due_offset": "Week 3", "percentage": 40},
        {"title": "Production launch & full handover", "due_offset": "Final delivery", "percentage": 30},
    ]


def _deterministic_parse(
    notes: str,
    client_name: str,
    client_company: str,
    currency: str,
    lang: str,
) -> dict:
    is_fr = (lang or "en").lower().startswith("fr")
    currency = currency if currency in DEFAULT_BUDGETS else "EUR"
    budget = _extract_budget(notes, currency)
    title = _infer_title(notes, client_company, client_name, is_fr)
    deliverables = _extract_deliverables(notes, is_fr)
    line_items = _build_line_items(budget, is_fr)
    milestones = _build_milestones(is_fr)

    target_org = client_company.strip() or client_name.strip() or "your team"
    if is_fr:
        summary = (
            f"Suite à notre échange de découverte avec {client_name or target_org}, cette proposition détaille "
            f"la conception, le développement et la mise en production de la solution dédiée à {target_org}. "
            f"L'approche est structurée en 3 jalons clairs (30/40/30) afin de garantir une livraison rapide, "
            f"mesurable et sans risque opérationnel."
        )
    else:
        summary = (
            f"Following our discovery call with {client_name or target_org}, this proposal outlines the "
            f"end-to-end architecture, engineering, and launch plan tailored for {target_org}. "
            f"Execution is structured around three transparent 30/40/30 delivery milestones to ensure "
            f"predictable velocity, crisp quality assurance, and measurable business ROI."
        )

    return {
        "title": title,
        "executive_summary": summary,
        "deliverables": deliverables,
        "line_items": line_items,
        "milestones": milestones,
        "tax_rate": float(CURRENCY_TAX_DEFAULTS.get(currency, Decimal("20.00"))),
        "deposit_percent": 30,
        "validity_days": 14,
        "engine": "deterministic",
    }


def _call_groq_api(
    api_key: str,
    notes: str,
    client_name: str,
    client_company: str,
    currency: str,
    lang: str,
) -> dict | None:
    language_label = "French" if (lang or "en").lower().startswith("fr") else "English"
    system_prompt = (
        "You are CloseAI, an executive B2B proposal architect. "
        "Return ONLY valid JSON with keys: title (string), executive_summary (string), "
        "deliverables (array of 4-6 strings), line_items (array of 3-5 objects with title, description, "
        "quantity (number), unit_price (number)), milestones (array of 3 objects with title, due_offset, "
        "percentage summing to 100 with first milestone 30). "
        f"Write all text in {language_label}. Currency is {currency}."
    )
    user_prompt = (
        f"Client Name: {client_name}\n"
        f"Client Company: {client_company}\n"
        f"Currency: {currency}\n"
        f"Discovery Notes:\n{notes}"
    )

    body = json.dumps(
        {
            "model": "llama-3.3-70b-versatile",
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CloseAI/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if (
            isinstance(parsed, dict)
            and parsed.get("title")
            and isinstance(parsed.get("line_items"), list)
            and len(parsed["line_items"]) > 0
        ):
            parsed.setdefault("deliverables", [])
            parsed.setdefault("milestones", _build_milestones((lang or "en").lower().startswith("fr")))
            parsed.setdefault("tax_rate", float(CURRENCY_TAX_DEFAULTS.get(currency, Decimal("20.00"))))
            parsed.setdefault("deposit_percent", 30)
            parsed.setdefault("validity_days", 14)
            parsed["engine"] = "groq"
            return parsed
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError):
        return None
    return None


def generate_proposal_payload(
    notes: str,
    client_name: str,
    client_company: str = "",
    currency: str = "EUR",
    lang: str = "en",
) -> dict:
    """Generate a structured proposal payload via Groq (if configured) or deterministic parser."""
    normalized_currency = (currency or "EUR").upper()
    if normalized_currency not in DEFAULT_BUDGETS:
        normalized_currency = "EUR"

    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if api_key:
        groq_result = _call_groq_api(
            api_key=api_key,
            notes=notes,
            client_name=client_name,
            client_company=client_company,
            currency=normalized_currency,
            lang=lang,
        )
        if groq_result is not None:
            return groq_result

    return _deterministic_parse(
        notes=notes,
        client_name=client_name,
        client_company=client_company,
        currency=normalized_currency,
        lang=lang,
    )


def seed_sample_proposals() -> list[Proposal]:
    """Populate 2 realistic sample proposals if the database is currently empty."""
    if Proposal.objects.exists():
        return []

    now = timezone.now()

    p1 = Proposal.objects.create(
        reference=generate_reference(),
        title="B2B Revenue Analytics & AI Copilot Platform — Veloce Cloud SAS",
        client_name="Camille Laurent",
        client_company="Veloce Cloud SAS",
        client_email="c.laurent@velocecloud.eu",
        currency=Proposal.CURRENCY_EUR,
        status=Proposal.STATUS_SENT,
        executive_summary=(
            "Following our architecture review with Veloce Cloud SAS, this proposal outlines the "
            "delivery of a unified revenue analytics cockpit paired with an AI deal-qualification "
            "copilot. The platform replaces manual spreadsheet reporting with live pipeline visibility "
            "and automated executive summaries."
        ),
        deliverables=[
            "Executive KPI cockpit with live ARR, churn & cohort attribution",
            "AI Deal Copilot integrated with HubSpot CRM & call transcripts",
            "Role-based workspace permissions & SOC2-aligned audit logging",
            "Automated QA suite, Docker deployment & team enablement handover",
        ],
        tax_rate=Decimal("20.00"),
        deposit_percent=30,
        validity_days=14,
        source_notes=(
            "Discovery call with Camille Laurent (VP Ops, Veloce Cloud). Budget around 16,500 EUR. "
            "Needs live revenue dashboard, HubSpot sync, AI copilot for account executives, and clean RBAC."
        ),
    )
    LineItem.objects.bulk_create(
        [
            LineItem(
                proposal=p1,
                title="Architecture Blueprint & Design System",
                description="Data modeling, HubSpot webhook mapping, and high-contrast editorial UI kit.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("2500.00"),
            ),
            LineItem(
                proposal=p1,
                title="Revenue Analytics Cockpit & CRM Sync",
                description="Real-time ARR metrics, cohort charts, and bi-directional HubSpot connector.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("7500.00"),
            ),
            LineItem(
                proposal=p1,
                title="AI Deal Copilot & Transcript Engine",
                description="Automated call note extraction, next-step recommendations, and summary exports.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("4500.00"),
            ),
            LineItem(
                proposal=p1,
                title="QA Hardening, Cloud Launch & Handover",
                description="End-to-end automated tests, staging sign-off, and production onboarding.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("2000.00"),
            ),
        ]
    )
    Milestone.objects.bulk_create(
        [
            Milestone(proposal=p1, title="Kickoff deposit & architecture sign-off", due_offset="Upon signature", percentage=30),
            Milestone(proposal=p1, title="Staging beta & HubSpot sync validation", due_offset="Week 3", percentage=40),
            Milestone(proposal=p1, title="Production launch & team handover", due_offset="Week 5", percentage=30),
        ]
    )

    p2 = Proposal.objects.create(
        reference=generate_reference(),
        title="Client Onboarding Portal & Automated Billing — Northstar Ledger Inc.",
        client_name="Marcus Vance",
        client_company="Northstar Ledger Inc.",
        client_email="marcus@northstarledger.io",
        currency=Proposal.CURRENCY_USD,
        status=Proposal.STATUS_SIGNED,
        executive_summary=(
            "Designed for Northstar Ledger Inc., this engagement delivers a self-serve enterprise "
            "onboarding portal with automated KYB document collection, e-signature approval flows, "
            "and instant Stripe ACH/card deposit collection."
        ),
        deliverables=[
            "Branded multi-step client onboarding & KYB document vault",
            "Instant proposal e-signature & immutable audit timestamping",
            "Stripe billing & automated 30% kickoff deposit checkout",
            "Ops admin console with SLA alerts & CSV/PDF compliance exports",
        ],
        tax_rate=Decimal("0.00"),
        deposit_percent=30,
        validity_days=14,
        source_notes=(
            "Call with Marcus Vance at Northstar Ledger. Target budget $12,000 USD. "
            "Wants faster enterprise onboarding, e-sign flow, and automated 30% Stripe deposit."
        ),
        signed_at=now - timedelta(days=1),
        signed_by_name="Marcus Vance",
    )
    LineItem.objects.bulk_create(
        [
            LineItem(
                proposal=p2,
                title="Onboarding UX Flow & Compliance Schema",
                description="Interactive onboarding journey, KYB checklist, and encrypted document storage.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("2400.00"),
            ),
            LineItem(
                proposal=p2,
                title="Self-Serve Client Portal & E-Sign Engine",
                description="Portal frontend, approval audit trail, and automated client notifications.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("5600.00"),
            ),
            LineItem(
                proposal=p2,
                title="Stripe Billing & Deposit Automation",
                description="Webhook-verified deposit settlement, invoice receipts, and ops ledger sync.",
                quantity=Decimal("1.00"),
                unit_price=Decimal("4000.00"),
            ),
        ]
    )
    Milestone.objects.bulk_create(
        [
            Milestone(proposal=p2, title="Kickoff retainer & UX blueprint", due_offset="Upon signature", percentage=30),
            Milestone(proposal=p2, title="Portal staging release & Stripe sandbox QA", due_offset="Week 2", percentage=40),
            Milestone(proposal=p2, title="Production go-live & compliance handover", due_offset="Week 4", percentage=30),
        ]
    )

    return [p1, p2]


FOLLOW_UP_TONES = ("consultative", "executive", "urgent")
FOLLOW_UP_LANGS = ("fr", "en")


def _format_currency_amount(amount: Decimal, currency: str, is_fr: bool) -> str:
    quantized = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if currency == "XAF":
        whole = int(quantized.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        sep = " " if is_fr else ","
        return f"{whole:,}".replace(",", sep) + " FCFA"

    formatted = f"{quantized:,.2f}"
    if is_fr:
        formatted = formatted.replace(",", " ").replace(".", ",")
        if currency == "EUR":
            return f"{formatted} €"
        if currency == "USD":
            return f"{formatted} $"
        return f"{formatted} {currency}"

    if currency == "EUR":
        return f"€{formatted}"
    if currency == "USD":
        return f"${formatted}"
    return f"{currency} {formatted}"


def _build_deterministic_follow_up(
    proposal: Proposal,
    *,
    tone: str,
    lang: str,
    custom_context: str = "",
    public_url: str = "",
) -> dict:
    is_fr = lang == "fr"
    _, _, total, deposit_amount = proposal.compute_totals()
    total_str = _format_currency_amount(total, proposal.currency, is_fr)
    deposit_str = _format_currency_amount(deposit_amount, proposal.currency, is_fr)
    client_first = (proposal.client_name.strip().split() or ["Client"])[0]
    company = proposal.client_company.strip()
    org_label = company or proposal.client_name.strip() or ("votre équipe" if is_fr else "your team")

    deliverables = [str(d).strip() for d in (proposal.deliverables or []) if str(d).strip()][:3]
    if deliverables:
        deliverables_block = "\n".join(f"- {item}" for item in deliverables)
    else:
        deliverables_block = (
            "- Architecture technique, livraison par jalons (30/40/30) et mise en production"
            if is_fr
            else "- Technical architecture, 30/40/30 milestone delivery, and production launch"
        )

    expires = proposal.expires_at
    expiry_str = expires.strftime("%d/%m/%Y") if (expires and is_fr) else (expires.strftime("%Y-%m-%d") if expires else "")

    portal_line = ""
    if public_url:
        portal_line = (
            f"\nAccès direct au portail client : {public_url}"
            if is_fr
            else f"\nDirect client portal link: {public_url}"
        )

    context_line = ""
    if custom_context:
        context_line = (
            f"\nPrécision complémentaire : {custom_context}"
            if is_fr
            else f"\nAdditional note: {custom_context}"
        )

    is_awaiting_deposit = proposal.status == Proposal.Status.SIGNED
    is_paid = proposal.status == Proposal.Status.DEPOSIT_PAID

    if is_fr:
        if tone == "consultative":
            subject = f"[{proposal.reference}] Suite à notre proposition pour {org_label}"
            cta = "Planifier un point rapide de 15 minutes ou valider directement sur le portail"
            status_clause = (
                f"Votre signature est bien enregistrée ; il ne reste plus qu'à confirmer l'acompte de {deposit_str} ({proposal.deposit_percent} %) pour lancer le premier sprint."
                if is_awaiting_deposit
                else (
                    f"L'acompte de {deposit_str} est confirmé et notre équipe prépare l'atelier de lancement."
                    if is_paid
                    else f"Je reviens vers vous au sujet de la proposition « {proposal.title} » (investissement total : {total_str}, acompte de démarrage : {deposit_str})."
                )
            )
            body = (
                f"Bonjour {client_first},\n\n"
                f"{status_clause}\n\n"
                f"Pour mémoire, le périmètre couvre notamment :\n"
                f"{deliverables_block}\n"
                f"{context_line}{portal_line}\n\n"
                f"Avez-vous des questions techniques, budgétaires ou sur le calendrier des jalons ? "
                f"Je reste disponible pour ajuster un point si besoin ou avancer vers le démarrage.\n\n"
                f"Bien cordialement,"
            ).strip()
        elif tone == "executive":
            subject = f"[{proposal.reference}] Synthèse exécutive & lancement — {org_label}"
            cta = "Valider la signature électronique et déclencher le jalon de démarrage (30 %)"
            status_clause = (
                f"Proposition signée — règlement de l'acompte d'ouverture ({deposit_str}) requis pour réserver l'équipe."
                if is_awaiting_deposit
                else (
                    f"Dossier validé et financé ({deposit_str}) — prêt pour le kick-off."
                    if is_paid
                    else f"Synthèse décisionnelle pour « {proposal.title} » : montant global {total_str} (acompte {proposal.deposit_percent} % soit {deposit_str})."
                )
            )
            body = (
                f"Bonjour {client_first},\n\n"
                f"{status_clause}\n\n"
                f"Livrables clés orientés ROI :\n"
                f"{deliverables_block}\n"
                f"{context_line}{portal_line}\n\n"
                f"Objectif : verrouiller la feuille de route cette semaine afin de sécuriser la mise en production "
                f"selon l'échéancier 30/40/30.\n\n"
                f"Cordialement,"
            ).strip()
        else:  # urgent
            expiry_hint = f" (validité jusqu'au {expiry_str})" if expiry_str else ""
            subject = f"[{proposal.reference}] Action requise : créneau & validité — {org_label}"
            cta = "Confirmer la signature avant clôture du créneau de production"
            status_clause = (
                f"Votre proposition {proposal.reference} est signée, mais le créneau de démarrage reste bloqué tant que l'acompte de {deposit_str} n'est pas confirmé."
                if is_awaiting_deposit
                else (
                    f"Acompte confirmé ({deposit_str}) — merci de valider la date de kick-off dès aujourd'hui."
                    if is_paid
                    else f"Sauf retour rapide de votre part, les conditions tarifaires de {total_str} et notre créneau d'équipe{expiry_hint} arrivent à échéance."
                )
            )
            body = (
                f"Bonjour {client_first},\n\n"
                f"{status_clause}\n\n"
                f"Périmètre concerné :\n"
                f"{deliverables_block}\n"
                f"{context_line}{portal_line}\n\n"
                f"Merci de nous confirmer votre décision ou de finaliser la validation sur le portail client "
                f"afin de maintenir la date de lancement prévue.\n\n"
                f"Cordialement,"
            ).strip()
    else:
        if tone == "consultative":
            subject = f"[{proposal.reference}] Checking in on our proposal for {org_label}"
            cta = "Reply with any questions or review & sign via your client portal"
            status_clause = (
                f"Thank you for signing — once the {deposit_str} ({proposal.deposit_percent}%) kickoff deposit is settled, we can immediately open sprint 1."
                if is_awaiting_deposit
                else (
                    f"Your {deposit_str} deposit is confirmed and our engineering team is preparing kickoff."
                    if is_paid
                    else f"I wanted to follow up thoughtfully on \"{proposal.title}\" (total investment: {total_str}, kickoff deposit: {deposit_str})."
                )
            )
            body = (
                f"Hi {client_first},\n\n"
                f"{status_clause}\n\n"
                f"As a quick recap, the proposed scope includes:\n"
                f"{deliverables_block}\n"
                f"{context_line}{portal_line}\n\n"
                f"Would a brief 15-minute alignment call help clarify any technical assumptions or milestone timing "
                f"for {org_label}?\n\n"
                f"Best regards,"
            ).strip()
        elif tone == "executive":
            subject = f"[{proposal.reference}] Executive Brief & Next Steps — {org_label}"
            cta = "Complete e-signature and initiate the 30% kickoff milestone"
            status_clause = (
                f"Agreement signed — settling the {deposit_str} kickoff invoice activates our dedicated delivery pod."
                if is_awaiting_deposit
                else (
                    f"Deposit received ({deposit_str}) — ready for executive kickoff confirmation."
                    if is_paid
                    else f"Executive summary for \"{proposal.title}\": total investment {total_str} with {proposal.deposit_percent}% kickoff deposit ({deposit_str})."
                )
            )
            body = (
                f"Hi {client_first},\n\n"
                f"{status_clause}\n\n"
                f"Primary business outcomes:\n"
                f"{deliverables_block}\n"
                f"{context_line}{portal_line}\n\n"
                f"Approving this week keeps the 30/40/30 milestone schedule intact and preserves target go-live.\n\n"
                f"Best,"
            ).strip()
        else:  # urgent
            expiry_hint = f" (valid through {expiry_str})" if expiry_str else ""
            subject = f"[{proposal.reference}] Time-Sensitive: Delivery Slot & Validity — {org_label}"
            cta = "Finalize approval now to lock pricing and engineering allocation"
            status_clause = (
                f"Proposal {proposal.reference} is signed, however our reserved sprint window remains on hold pending the {deposit_str} kickoff deposit."
                if is_awaiting_deposit
                else (
                    f"Deposit confirmed ({deposit_str}) — please confirm kickoff availability today."
                    if is_paid
                    else f"Our reserved delivery capacity and quoted pricing of {total_str}{expiry_hint} are approaching expiration."
                )
            )
            body = (
                f"Hi {client_first},\n\n"
                f"{status_clause}\n\n"
                f"Covered deliverables:\n"
                f"{deliverables_block}\n"
                f"{context_line}{portal_line}\n\n"
                f"Please confirm today or complete sign-off on the client portal so we do not have to reassign "
                f"your dedicated engineering slot.\n\n"
                f"Regards,"
            ).strip()

    return {
        "tone": tone,
        "lang": lang,
        "subject": subject,
        "body": body,
        "call_to_action": cta,
        "recommended_channel": "email",
        "engine": "deterministic",
    }


def _call_groq_follow_up(
    api_key: str,
    proposal: Proposal,
    *,
    tone: str,
    lang: str,
    custom_context: str = "",
    public_url: str = "",
) -> dict | None:
    _, _, total, deposit_amount = proposal.compute_totals()
    is_fr = lang == "fr"
    language_label = "French" if is_fr else "English"
    tone_guidance = {
        "consultative": "warm, collaborative, helpful, inviting dialogue without pressure",
        "executive": "concise, board-ready, ROI- and milestone-focused",
        "urgent": "crisp, deadline-driven, highlighting validity window and capacity reservation",
    }[tone]

    system_prompt = (
        "You are CloseAI, an executive B2B deal-closing strategist. "
        "Return ONLY valid JSON with keys: subject (string), body (string), call_to_action (string). "
        f"Write strictly in {language_label} with a {tone_guidance} tone."
    )
    user_prompt = (
        f"Reference: {proposal.reference}\n"
        f"Title: {proposal.title}\n"
        f"Status: {proposal.status}\n"
        f"Client: {proposal.client_name} ({proposal.client_company})\n"
        f"Total: {_format_currency_amount(total, proposal.currency, is_fr)}\n"
        f"Deposit ({proposal.deposit_percent}%): {_format_currency_amount(deposit_amount, proposal.currency, is_fr)}\n"
        f"Deliverables: {', '.join(proposal.deliverables or [])}\n"
        f"Public Portal URL: {public_url or 'N/A'}\n"
        f"Additional Context: {custom_context or 'None'}"
    )

    body = json.dumps(
        {
            "model": "llama-3.3-70b-versatile",
            "temperature": 0.25,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CloseAI/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = raw["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        if (
            isinstance(parsed, dict)
            and isinstance(parsed.get("subject"), str)
            and parsed["subject"].strip()
            and isinstance(parsed.get("body"), str)
            and parsed["body"].strip()
        ):
            return {
                "tone": tone,
                "lang": lang,
                "subject": parsed["subject"].strip(),
                "body": parsed["body"].strip(),
                "call_to_action": str(parsed.get("call_to_action", "")).strip(),
                "recommended_channel": "email",
                "engine": "groq",
            }
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError):
        return None
    return None


def generate_follow_up_payload(
    proposal: Proposal,
    *,
    tone: str = "consultative",
    lang: str = "en",
    custom_context: str = "",
    public_url: str = "",
) -> dict:
    """Generate a 3-tone (consultative/executive/urgent) FR/EN follow-up message for a proposal."""
    normalized_tone = (tone or "consultative").strip().lower()
    if normalized_tone not in FOLLOW_UP_TONES:
        normalized_tone = "consultative"

    raw_lang = (lang or "en").strip().lower()
    normalized_lang = "fr" if raw_lang.startswith("fr") else "en"

    clean_context = (custom_context or "").strip()
    clean_url = (public_url or "").strip()

    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if api_key:
        groq_result = _call_groq_follow_up(
            api_key,
            proposal,
            tone=normalized_tone,
            lang=normalized_lang,
            custom_context=clean_context,
            public_url=clean_url,
        )
        if groq_result is not None:
            return groq_result

    return _build_deterministic_follow_up(
        proposal,
        tone=normalized_tone,
        lang=normalized_lang,
        custom_context=clean_context,
        public_url=clean_url,
    )
