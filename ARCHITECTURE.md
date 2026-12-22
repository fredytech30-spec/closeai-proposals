# CloseAI (Angular 19 + Django 5.2) — Principal Architecture & Design Charter

## 1. Backend Architecture — Django 5.2 (Zero Extra Pip Dependencies)
- **Layered Design** : `models.py` (TextChoices, CheckConstraints, version, `ProposalEvent` append-only immuable) → `exceptions.py` → `tokens.py` (`TimestampSigner`) → `services.py` (`transaction.atomic()` + `select_for_update()` + FSM) → `engine.py` (génération IA/déterministe + relances 3 tons) → `exporters.py` (CSV UTF-8 BOM anti-injection) → `openapi.py` (OpenAPI 3.1.0 + Swagger UI `/api/docs/`) → `views.py`.
- **Security & Observability** : `SecurityHeadersMiddleware` (`X-Request-ID`, `nosniff`, `Referrer-Policy`, `Cache-Control: no-store`) + `SlidingWindowRateLimitMiddleware` (`LocMemCache`, `429` + `Retry-After`) + `signature_hash` SHA-256.

## 2. Frontend Architecture — Angular 19 Standalone + Signals
- **Modular Structure** : `core/api/proposal-api.service.ts`, `core/store/proposal.store.ts` (Optimistic UI + rollback + debounced `PATCH`), `core/store/toast.store.ts`, `core/services/keyboard.service.ts`, `features/{pipeline,studio,portal}/`.
- **High-Craft Features** : Inline Line-Item & Milestone editors (garde-fou somme 100 %), HTML5 Canvas E-Signature Pad (Draw OR Type PNG), Native SVG Weighted Revenue Forecast Chart, Template Library Drawer, `Cmd+K` Command Palette, Deep-linking `?proposal=<id>&mode=client`.

## 3. Charte de Perfection Visuelle, WCAG 2.1 AA & Performance (Bloquante)
1. **Tokens & Typographie** : CSS modulaire (`_tokens.css`, `_components.css`, `_print.css`), `tabular-nums`, contraste `≥ 4.5:1`, `:focus-visible` sur tous boutons/lignes (`Enter` + `Space`).
2. **Skeletons & Optimistic UI** : Zéro flash ou spinner figé ; toasts flottants `aria-live="polite"` ; `@media (prefers-reduced-motion: reduce)`.
3. **Print / PDF A4** : `@page { size: A4; margin: 14mm 16mm; }`, signature Canvas haute DPI incluse, `break-inside: avoid`.
