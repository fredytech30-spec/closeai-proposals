# CloseAI (Angular 19 + Django 5) — Engineering Roadmap

Each item is a real, verifiable feature or quality upgrade. Mark `[x]` only after `python manage.py test -v 2` passes 100%.

- [ ] Add Django API endpoint `PATCH /api/proposals/<uuid:pk>/` to edit line items, tax rate, and deposit percentage live
- [ ] Add Angular inline Line Item Editor inside `proposal-portal.component.ts` connected to Django `PATCH`
- [ ] Add Django Proposal Activity Log model (`ProposalEvent`) recording creation, view, signature, and deposit timestamps
- [ ] Add Django Client Public Token URL (`GET /api/public/proposals/<token>/`) so clients can view/sign without admin access
- [ ] Add Django unit tests for `PATCH` updates, public token access, invalid currency/negative quantity validation, and CORS headers
- [ ] Add Automated Follow-Up Email Generator endpoint (`POST /api/proposals/<uuid:pk>/followup/`) in 3 tones (Gentle / Value / Final)
- [ ] Add Angular Revenue Forecast & Conversion Chart in `pipeline-board.component.ts` (signed vs pending weighted pipeline)
- [ ] Add Django CSV export endpoint (`GET /api/proposals/export/csv/`) for accounting & CRM sync
- [ ] Add Proposal Template Library (SaaS Retainer, Mobile App MVP, Design Sprint) in Angular `call-studio.component.ts`
- [ ] Add Django OpenAPI / JSON API documentation endpoint (`GET /api/schema/`)
- [ ] Add GitHub Actions CI workflow (`.github/workflows/ci.yml`) running `python manage.py test`
- [ ] Add Docker Compose healthchecks and production `gunicorn` configuration
