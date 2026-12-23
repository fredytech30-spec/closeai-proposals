# CloseAI (Angular 19 + Django 5.2) — Principal Engineering Roadmap (30 Tasks)

> Every Backend task must pass `python manage.py test -v 2` 100%. Every Angular task must keep TypeScript strict and synchronized with Django's API contract.

### Backend (Django 5.2 — 15 Tasks)
- [x] [Backend] Add Django OpenAPI / JSON API documentation endpoint (`GET /api/schema/`)
- [x] [Backend] Enrichir `models.py` (TextChoices, champs audit/signature_hash/version, CheckConstraints, `to_public_dict()`) et créer le modèle immuable `ProposalEvent` + migration `0002` — `backend/proposals/models.py`, `backend/proposals/migrations/`
- [x] [Backend] Créer la hiérarchie `exceptions.py` et le mapping HTTP JSON propre (`400/401/403/404/409`) — `backend/proposals/exceptions.py`, `backend/proposals/views.py`
- [x] [Backend] Implémenter les tokens publics signés `TimestampSigner` (`make_public_token`, `verify_public_token`) + tests — `backend/proposals/tokens.py`, `backend/proposals/tests.py`
- [ ] [Backend] Extraire la couche `services.py` avec `transaction.atomic()`, `select_for_update()`, FSM explicite, hash SHA-256 de signature et journalisation `ProposalEvent` — `backend/proposals/services.py`, `backend/proposals/views.py`
- [ ] [Backend] Sécuriser `generate_reference()` contre les collisions et ajouter `POST /api/proposals/<uuid:pk>/duplicate/` — `backend/proposals/engine.py`, `backend/proposals/services.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`
- [ ] [Backend] Implémenter l'édition live `PATCH /api/proposals/<uuid:pk>/` (métadonnées, `line_items`, `milestones = 100%`, optimistic locking `expected_version`, verrouillage post-signature `409`) — `backend/proposals/services.py`, `backend/proposals/views.py`
- [ ] [Backend] Exposer la timeline d'audit `GET /api/proposals/<uuid:pk>/events/` et inclure `public_token` + `events_count` dans `to_dict()` — `backend/proposals/models.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`
- [ ] [Backend] Créer le portail client public signé (`GET/POST /api/public/proposals/<token>/`, `/sign/`, `/pay-deposit/`) avec `view_count` atomique et masquage de `source_notes` — `backend/proposals/services.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`
- [ ] [Backend] Implémenter le moteur de relances 3 tons (`consultative`, `executive`, `urgent`, FR/EN) et `POST /api/proposals/<uuid:pk>/follow-up/` — `backend/proposals/engine.py`, `backend/proposals/services.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`
- [ ] [Backend] Implémenter l'export CSV comptable `GET /api/proposals/export.csv` (UTF-8 BOM, filtres, protection anti-injection CSV) — `backend/proposals/exporters.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`
- [ ] [Backend] Ajouter filtrage/recherche sur `GET /api/proposals/` (`?status=&currency=&q=`) et `GET /api/proposals/analytics/` (KPIs ORM sans N+1) — `backend/proposals/services.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`
- [x] [Backend] Configurer `CACHES` (`LocMemCache`), `LOGGING` structuré et env vars CORS/Rate-Limit dans `settings.py` — `backend/closeai_backend/settings.py`
- [ ] [Backend] Durcir `middleware.py` avec `SecurityHeadersMiddleware` (`X-Request-ID`, `nosniff`, `Cache-Control: no-store`) et `SlidingWindowRateLimitMiddleware` (`429` + `Retry-After`) — `backend/closeai_backend/middleware.py`
- [ ] [Backend] Upgrader `/api/schema/` en OpenAPI 3.1.0 complet et ajouter Swagger UI HTML sur `GET /api/docs/` + suite ≥ 25 tests Django — `backend/proposals/openapi.py`, `backend/proposals/views.py`, `backend/proposals/urls.py`, `backend/proposals/tests.py`

### Frontend (Angular 19 Standalone + Signals — 15 Tasks)
- [ ] [Angular] Corriger le contrat API Django ↔ Angular (`notes`, `DEPOSIT_PAID → paid`, `patchProposal`) et extraire `ProposalApiService` — `frontend/src/app/core/api/proposal-api.service.ts`, `frontend/src/app/models/proposal.model.ts`
- [ ] [Angular] Créer `ToastStore` et `ToastContainerComponent` accessibles (`role="status"`, `aria-live="polite"`, action Annuler) — `frontend/src/app/core/store/toast.store.ts`, `frontend/src/app/shared/toast-container.component.ts`
- [ ] [Angular] Créer `ProposalStore` réactif Signals avec Optimistic UI, indicateur `saving/saved` et rollback sur erreur — `frontend/src/app/core/store/proposal.store.ts`, `frontend/src/app/services/proposal.service.ts`
- [ ] [Angular] Restructurer le Design System CSS en partials modulaires (`_tokens.css`, `_components.css`, `_print.css`) avec `:focus-visible` et `prefers-reduced-motion` — `frontend/src/styles/`
- [ ] [Angular] Implémenter le deep-linking URL (`?proposal=<id>&mode=client`) et la persistance d'état — `frontend/src/app/app.component.ts`
- [ ] [Angular] Enrichir `PipelineBoardComponent` avec recherche temps réel, tri multi-colonnes, états vides illustrés et actions rapides — `frontend/src/app/components/pipeline-board.component.ts`
- [ ] [Angular] Créer le graphique SVG natif `RevenueForecastChartComponent` (CA brut vs pondéré par statut + tooltips) — `frontend/src/app/features/pipeline/revenue-forecast-chart.component.ts`
- [ ] [Angular] Construire la bibliothèque de 5 templates B2B (`TemplateLibraryDrawerComponent`) — `frontend/src/app/core/data/proposal-templates.data.ts`, `frontend/src/app/features/studio/template-library-drawer.component.ts`
- [ ] [Angular] Enrichir `CallStudioComponent` avec estimateur live (jours/TJM/budget) et raccourci `Ctrl/⌘ + Enter` — `frontend/src/app/components/call-studio.component.ts`
- [ ] [Angular] Créer l'éditeur inline `LineItemsEditorComponent` synchronisé avec Django `PATCH` (debounced 600ms) — `frontend/src/app/features/portal/line-items-editor.component.ts`
- [ ] [Angular] Créer l'éditeur inline `MilestonesEditorComponent` avec garde-fou somme = 100 % et bouton Rééquilibrer 30/40/30 — `frontend/src/app/features/portal/milestones-editor.component.ts`
- [ ] [Angular] Créer le pad de signature HTML5 Canvas `SignaturePadComponent` (Dessiner haute DPI OU Taper calligraphique PNG) — `frontend/src/app/features/portal/signature-pad.component.ts`
- [ ] [Angular] Intégrer `SignaturePadComponent` et le certificat visuel (écran + PDF A4) dans `ProposalPortalComponent` — `frontend/src/app/components/proposal-portal.component.ts`
- [ ] [Angular] Implémenter `KeyboardService` et `CommandPaletteComponent` (`⌘K`/`Ctrl+K`, `N`, `Esc`, `Space` sur lignes) — `frontend/src/app/core/services/keyboard.service.ts`, `frontend/src/app/shared/command-palette.component.ts`
- [ ] [DevOps] Ajouter `.github/workflows/ci.yml` (Django `manage.py test` + Angular build) et `docker-compose.yml` healthchecks + `CHANGELOG.md` — `.github/workflows/ci.yml`, `docker-compose.yml`, `CHANGELOG.md`
