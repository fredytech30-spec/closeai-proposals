import { Injectable, inject, signal } from '@angular/core';
import {
  DealStatus,
  FollowUpRequest,
  FollowUpResponse,
  GenerateProposalPayload,
  LineItem,
  Milestone,
  PatchProposalPayload,
  Proposal,
  ProposalEventsResponse,
  ProposalFilters,
  SignProposalPayload,
  asRecord,
  normalizeProposal,
} from '../models/proposal.model';
import { ApiClientError, ProposalApiService } from '../core/api/proposal-api.service';

const STORAGE_KEY = 'closeai_angular_proposals_v1';

const SEED_PROPOSALS: Proposal[] = [
  normalizeProposal({
    id: 'prop-2026-001',
    reference: 'CL-2026-014',
    title: 'Plateforme Analytique Trésorerie & Onboarding B2B',
    client_name: 'Claire Delacroix',
    client_company: 'KronoPay SAS',
    client_email: 'c.delacroix@kronopay.io',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'DEPOSIT_PAID',
    executive_summary:
      "Refonte complète du parcours d'activation bancaire et déploiement d'un cockpit de trésorerie temps réel pour réduire l'abandon onboarding de 42% à moins de 15% avant la Série A.",
    pain_points: [
      "Taux d'abandon de 42% sur le tunnel de connexion bancaire actuel",
      'Manque de cohérence UI entre le produit web et le portail administrateur',
      'Absence de tableaux de bord prédictifs pour les DAF clients',
    ],
    deliverables: [
      'Audit UX & architecture parcours activation (Figma + prototypes)',
      'Design System Angular 19 modulaire (32 composants documentés)',
      'Cockpit Trésorerie Temps Réel connecté aux webhooks Django',
      'Recette QA, instrumentation analytics & déploiement production',
    ],
    line_items: [
      {
        id: 'li-1',
        title: 'Discovery, Audit UX & Architecture Produit',
        description: 'Cartographie des frictions onboarding, wireframes haute fidélité et specs API.',
        quantity: 5,
        unit_price: 950,
        line_total: 4750,
      },
      {
        id: 'li-2',
        title: 'Design System & Interface Angular 19',
        description: 'Bibliothèque de composants Standalone, gestion Signals et état temps réel.',
        quantity: 14,
        unit_price: 1050,
        line_total: 14700,
      },
      {
        id: 'li-3',
        title: 'Intégration API Django, Tests & Mise en Production',
        description: 'Connexion sécurisée, tests end-to-end, monitoring et passation équipe.',
        quantity: 9,
        unit_price: 1050,
        line_total: 9450,
      },
    ],
    milestones: [
      {
        id: 'ms-1',
        title: 'Acompte de lancement (30%)',
        percentage: 30,
        amount: 8670,
        due_offset: 'À la signature du devis',
        paid: true,
      },
      {
        id: 'ms-2',
        title: 'Jalon Beta & Recette (40%)',
        percentage: 40,
        amount: 11560,
        due_offset: 'Validation environnement staging (Semaine 4)',
        paid: false,
      },
      {
        id: 'ms-3',
        title: 'Solde Mise en Production (30%)',
        percentage: 30,
        amount: 8670,
        due_offset: 'Livraison finale & passation (Semaine 6)',
        paid: false,
      },
    ],
    subtotal: 28900,
    tax_rate: 0,
    tax: 0,
    total: 28900,
    deposit_percent: 30,
    deposit_amount: 8670,
    deposit_paid: true,
    deposit_paid_at: '2026-12-14T15:22:00Z',
    validity_days: 14,
    timeline_weeks: 6,
    valid_until: '2027-01-15',
    created_at: '2026-12-12T09:15:00Z',
    signed_by_name: 'Claire Delacroix',
    signed_role: 'VP Product, KronoPay SAS',
    signed_at: '2026-12-14T14:40:00Z',
    source_notes:
      "Refonte du tunnel d'onboarding bancaire et dashboard trésorerie temps réel sous 6 semaines.",
  }),
  normalizeProposal({
    id: 'prop-2026-002',
    reference: 'CL-2026-015',
    title: 'AI Freight Support Triage Copilot & SLA Hub',
    client_name: 'Marcus Vance',
    client_company: 'Helios Logistics Inc.',
    client_email: 'mvance@helioslogistics.com',
    agency_name: 'CloseAI Studio',
    currency: 'USD',
    status: 'SIGNED',
    executive_summary:
      'Deployment of an AI-assisted freight exception triage copilot integrated with Zendesk and ERP workflows, reducing manual response handling time by 60% with human-in-the-loop controls.',
    pain_points: [
      '1,800+ weekly freight exception tickets triaged manually across disconnected tools',
      'SLA breaches on high-value cold-chain shipments due to slow routing',
      'Zero audit trail on escalation decisions for SOC2 compliance',
    ],
    deliverables: [
      'LLM Triage & Draft Engine with confidence scoring and guardrails',
      'Operator Approval Queue UI & real-time SLA breach alerts',
      'Zendesk + ERP bi-directional sync & immutable audit logs',
    ],
    line_items: [
      {
        id: 'li-4',
        title: 'AI Workflow Architecture & Prompt Evaluation Suite',
        description: 'Taxonomy design, golden dataset evaluation, and latency/cost benchmarking.',
        quantity: 6,
        unit_price: 1200,
        line_total: 7200,
      },
      {
        id: 'li-5',
        title: 'Copilot Backend & Zendesk/ERP Connectors',
        description: 'Django REST orchestration, webhook ingestion, and role-based audit logging.',
        quantity: 14,
        unit_price: 1250,
        line_total: 17500,
      },
      {
        id: 'li-6',
        title: 'Supervisor Console & Production Hardening',
        description: 'Human-in-the-loop review workspace, SLA metrics, and security review.',
        quantity: 9,
        unit_price: 1200,
        line_total: 10800,
      },
    ],
    milestones: [
      {
        id: 'ms-4',
        title: 'Kickoff Deposit (30%)',
        percentage: 30,
        amount: 10650,
        due_offset: 'Upon proposal signature',
        paid: false,
      },
      {
        id: 'ms-5',
        title: 'Staging Pilot Delivery (40%)',
        percentage: 40,
        amount: 14200,
        due_offset: 'End of Week 3 pilot sign-off',
        paid: false,
      },
      {
        id: 'ms-6',
        title: 'Production Handover (30%)',
        percentage: 30,
        amount: 10650,
        due_offset: 'Go-live & team enablement (Week 5)',
        paid: false,
      },
    ],
    subtotal: 35500,
    tax_rate: 0,
    tax: 0,
    total: 35500,
    deposit_percent: 30,
    deposit_amount: 10650,
    deposit_paid: false,
    deposit_paid_at: null,
    validity_days: 14,
    timeline_weeks: 5,
    valid_until: '2027-01-20',
    created_at: '2026-12-16T16:30:00Z',
    signed_by_name: 'Marcus Vance',
    signed_role: 'Chief Operating Officer',
    signed_at: '2026-12-18T11:05:00Z',
    source_notes:
      'Internal AI triage & response copilot for 1,800 weekly freight exception tickets, 5 weeks.',
  }),
  normalizeProposal({
    id: 'prop-2026-003',
    reference: 'CL-2026-016',
    title: 'Portail Commandes B2B & Encaissement Mobile',
    client_name: 'Aminata Diallo',
    client_company: 'Teranga Distribution',
    client_email: 'a.diallo@terangadist.sn',
    agency_name: 'CloseAI Studio',
    currency: 'XAF',
    status: 'SENT',
    view_count: 3,
    executive_summary:
      'Digitalisation du réseau de 450 points de vente avec prise de commande B2B autonome, réconciliation Mobile Money et pilotage des stocks en temps réel.',
    pain_points: [
      '18% d’erreurs de facturation liées aux commandes prises sur WhatsApp/Excel',
      'Ruptures de stock fréquentes sur les références à forte rotation',
      'Délais de rapprochement bancaire et mobile money de 5 jours',
    ],
    deliverables: [
      'Portail Distributeurs Mobile-First (catalogue, tarifs négociés, suivi livraison)',
      'Intégration paiements Mobile Money avec reçus automatiques',
      'Tableau de bord Direction (marges, encours, alertes réassort)',
    ],
    line_items: [
      {
        id: 'li-7',
        title: 'Cadrage Métier, UX Mobile-First & Modèle Données',
        description: 'Ateliers terrain distributeurs, maquettes interactives et architecture API.',
        quantity: 6,
        unit_price: 450000,
        line_total: 2700000,
      },
      {
        id: 'li-8',
        title: 'Développement Portail B2B & Back-office Stocks',
        description: 'Catalogue temps réel, gestion remises paliers et génération factures PDF.',
        quantity: 18,
        unit_price: 450000,
        line_total: 8100000,
      },
      {
        id: 'li-9',
        title: 'Connecteurs Mobile Money & Déploiement Pilote',
        description: 'Webhooks paiement, réconciliation comptable et formation équipe commerciale.',
        quantity: 8,
        unit_price: 450000,
        line_total: 3600000,
      },
    ],
    milestones: [
      {
        id: 'ms-7',
        title: 'Acompte de démarrage (30%)',
        percentage: 30,
        amount: 4320000,
        due_offset: 'À la signature du contrat',
        paid: false,
      },
      {
        id: 'ms-8',
        title: 'Recette Pilote 50 Boutiques (40%)',
        percentage: 40,
        amount: 5760000,
        due_offset: 'Validation pilote Semaine 5',
        paid: false,
      },
      {
        id: 'ms-9',
        title: 'Déploiement National (30%)',
        percentage: 30,
        amount: 4320000,
        due_offset: 'Mise en production complète Semaine 8',
        paid: false,
      },
    ],
    subtotal: 14400000,
    tax_rate: 0,
    tax: 0,
    total: 14400000,
    deposit_percent: 30,
    deposit_amount: 4320000,
    deposit_paid: false,
    deposit_paid_at: null,
    validity_days: 14,
    timeline_weeks: 8,
    valid_until: '2027-01-25',
    created_at: '2026-12-19T10:00:00Z',
    source_notes:
      'Portail B2B pour 450 points de vente avec paiement Mobile Money et tableau de bord stocks.',
  }),
  normalizeProposal({
    id: 'prop-2026-004',
    reference: 'CL-2026-017',
    title: 'Refonte E-Commerce Headless & Configurateur 3D',
    client_name: 'Julien Mercier',
    client_company: 'Maison Verre & Bois',
    client_email: 'j.mercier@verrebois.fr',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'SENT',
    view_count: 0,
    executive_summary:
      'Migration vers une vitrine headless ultra-rapide avec configurateur sur-mesure et calcul de devis instantané pour augmenter le taux de conversion B2C/architectes.',
    pain_points: [
      'Temps de chargement mobile de 5,8s pénalisant le SEO et la conversion',
      'Devis sur-mesure traités manuellement en 48h par les conseillers',
    ],
    deliverables: [
      'Boutique Headless SEO-first & tunnel checkout optimisé',
      'Configurateur dimensions/finitions avec tarification dynamique',
      'Sync ERP stocks et expéditions transporteurs spécialisés',
    ],
    line_items: [
      {
        id: 'li-10',
        title: 'Direction Artistique & Prototypage Configurateur',
        description: 'UX éditoriale sobre, parcours mobile et règles de tarification sur-mesure.',
        quantity: 5,
        unit_price: 900,
        line_total: 4500,
      },
      {
        id: 'li-11',
        title: 'Développement Vitrine Headless & Moteur Devis',
        description: 'Frontend performant, panier hybride standard/sur-mesure et paiement Stripe.',
        quantity: 15,
        unit_price: 950,
        line_total: 14250,
      },
    ],
    milestones: [
      {
        id: 'ms-10',
        title: 'Acompte de lancement (30%)',
        percentage: 30,
        amount: 5625,
        due_offset: 'À la signature',
        paid: false,
      },
      {
        id: 'ms-11',
        title: 'Validation Staging (40%)',
        percentage: 40,
        amount: 7500,
        due_offset: 'Semaine 4',
        paid: false,
      },
      {
        id: 'ms-12',
        title: 'Mise en ligne (30%)',
        percentage: 30,
        amount: 5625,
        due_offset: 'Semaine 6',
        paid: false,
      },
    ],
    subtotal: 18750,
    tax_rate: 0,
    tax: 0,
    total: 18750,
    deposit_percent: 30,
    deposit_amount: 5625,
    deposit_paid: false,
    deposit_paid_at: null,
    validity_days: 14,
    timeline_weeks: 6,
    valid_until: '2027-01-28',
    created_at: '2026-12-20T14:20:00Z',
    source_notes: 'Refonte boutique headless et configurateur mobilier sur-mesure.',
  }),
];

@Injectable({ providedIn: 'root' })
export class ProposalService {
  private readonly api = inject(ProposalApiService);

  readonly proposals = signal<Proposal[]>(this.loadLocalProposals());
  readonly loading = signal<boolean>(false);
  readonly error = signal<string | null>(null);
  readonly backendConnected = signal<boolean>(false);

  async fetchProposals(filters?: ProposalFilters): Promise<void> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const response = await this.api.listProposals(filters);
      this.backendConnected.set(true);
      if (response.proposals.length > 0 || filters) {
        this.proposals.set(response.proposals);
        if (!filters) {
          this.saveLocalProposals(response.proposals);
        }
      }
    } catch (err) {
      if (this.shouldFallbackOffline(err)) {
        this.backendConnected.set(false);
        this.proposals.set(this.loadLocalProposals());
      } else {
        this.error.set(this.extractErrorMessage(err));
      }
    } finally {
      this.loading.set(false);
    }
  }

  async generateProposal(payload: GenerateProposalPayload): Promise<Proposal> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const created = await this.api.generateProposal(payload);
      this.backendConnected.set(true);
      this.upsertLocalProposal(created);
      return created;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this.backendConnected.set(true);
        this.error.set(this.extractErrorMessage(err));
        throw err;
      }
      this.backendConnected.set(false);
      const generated = this.buildLocalProposal(payload);
      this.upsertLocalProposal(generated);
      return generated;
    } finally {
      this.loading.set(false);
    }
  }

  async patchProposal(id: string, payload: PatchProposalPayload): Promise<Proposal> {
    this.error.set(null);

    try {
      const updated = await this.api.patchProposal(id, payload);
      this.backendConnected.set(true);
      this.upsertLocalProposal(updated);
      return updated;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this.backendConnected.set(true);
        this.error.set(this.extractErrorMessage(err));
        throw err;
      }
      this.backendConnected.set(false);
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const patched = this.applyLocalPatch(existing, payload);
      this.upsertLocalProposal(patched);
      return patched;
    }
  }

  async duplicateProposal(id: string): Promise<Proposal> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const duplicated = await this.api.duplicateProposal(id);
      this.backendConnected.set(true);
      this.upsertLocalProposal(duplicated);
      return duplicated;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this.backendConnected.set(true);
        this.error.set(this.extractErrorMessage(err));
        throw err;
      }
      this.backendConnected.set(false);
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const duplicated = normalizeProposal({
        ...existing,
        id: `prop-${Date.now()}`,
        reference: `CL-${new Date().getFullYear()}-${String(this.proposals().length + 18).padStart(3, '0')}`,
        title: `${existing.title} (Copy)`,
        status: 'DRAFT',
        signed_by_name: '',
        signed_role: null,
        signed_at: null,
        signature_image: '',
        signature_hash: '',
        deposit_paid: false,
        deposit_paid_at: null,
        view_count: 0,
        last_viewed_at: null,
        version: 1,
        created_at: new Date().toISOString(),
      });
      this.upsertLocalProposal(duplicated);
      return duplicated;
    } finally {
      this.loading.set(false);
    }
  }

  async signProposal(id: string, payload: SignProposalPayload): Promise<Proposal> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const updated = await this.api.signProposal(id, payload);
      this.backendConnected.set(true);
      const enriched = payload.signed_role
        ? { ...updated, signed_role: payload.signed_role }
        : updated;
      this.upsertLocalProposal(enriched);
      return enriched;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this.backendConnected.set(true);
        this.error.set(this.extractErrorMessage(err));
        throw err;
      }
      this.backendConnected.set(false);
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const signerName = (payload.signerName ?? payload.signed_by ?? '').trim();
      const updated = normalizeProposal({
        ...existing,
        status: existing.deposit_paid ? 'DEPOSIT_PAID' : 'SIGNED',
        signed_by_name: signerName,
        signed_role: (payload.signed_role ?? '').trim() || 'Authorized Signatory',
        signed_at: new Date().toISOString(),
        signature_image: payload.signatureImage ?? existing.signature_image,
        version: existing.version + 1,
      });
      this.upsertLocalProposal(updated);
      return updated;
    } finally {
      this.loading.set(false);
    }
  }

  async payDeposit(id: string): Promise<Proposal> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const updated = await this.api.payDeposit(id);
      this.backendConnected.set(true);
      this.upsertLocalProposal(updated);
      return updated;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this.backendConnected.set(true);
        this.error.set(this.extractErrorMessage(err));
        throw err;
      }
      this.backendConnected.set(false);
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const updatedMilestones = existing.milestones.map((m, idx) =>
        idx === 0 ? { ...m, paid: true } : m
      );
      const updated = normalizeProposal({
        ...existing,
        status: 'DEPOSIT_PAID',
        deposit_paid: true,
        deposit_paid_at: new Date().toISOString(),
        milestones: updatedMilestones,
        version: existing.version + 1,
      });
      this.upsertLocalProposal(updated);
      return updated;
    } finally {
      this.loading.set(false);
    }
  }

  async updateStatus(id: string, status: DealStatus): Promise<Proposal> {
    this.error.set(null);
    const existing = this.proposals().find((p) => p.id === id);

    try {
      let updated: Proposal;
      if (status === 'sent') {
        updated = await this.api.sendProposal(id);
      } else if (status === 'viewed' && existing?.public_token) {
        const publicView = await this.api.getPublicProposal(existing.public_token);
        updated = {
          ...existing,
          ...publicView,
          source_notes: existing.source_notes,
          call_notes: existing.call_notes,
          public_token: existing.public_token,
          status: 'viewed',
        };
      } else if (status === 'paid') {
        updated = await this.api.payDeposit(id);
      } else {
        throw new ApiClientError({
          message: `Unsupported status transition '${status}'.`,
          status: 0,
          code: 'local_only_transition',
          isNetworkError: true,
        });
      }

      this.backendConnected.set(true);
      this.upsertLocalProposal(updated);
      return updated;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this.backendConnected.set(true);
        this.error.set(this.extractErrorMessage(err));
        throw err;
      }
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const updated: Proposal = { ...existing, status };
      this.upsertLocalProposal(updated);
      return updated;
    }
  }

  async getProposalEvents(id: string): Promise<ProposalEventsResponse> {
    return this.api.getProposalEvents(id);
  }

  async generateFollowUp(id: string, payload?: FollowUpRequest): Promise<FollowUpResponse> {
    return this.api.generateFollowUp(id, payload);
  }

  private shouldFallbackOffline(err: unknown): boolean {
    return !(err instanceof ApiClientError) || err.isNetworkError;
  }

  private extractErrorMessage(err: unknown): string {
    return err instanceof Error ? err.message : 'Unexpected API error.';
  }

  private applyLocalPatch(existing: Proposal, payload: PatchProposalPayload): Proposal {
    const nextLineItems = payload.line_items
      ? payload.line_items.map((item, idx) => {
          const qty = item.quantity ?? item.days ?? 1;
          const rate = item.unit_price ?? item.daily_rate ?? 0;
          return {
            id: `li-${Date.now()}-${idx}`,
            title: item.title,
            description: item.description ?? '',
            quantity: qty,
            unit_price: rate,
            line_total: Math.round(qty * rate * 100) / 100,
          };
        })
      : existing.line_items;

    const subtotal = nextLineItems.reduce((sum, item) => sum + item.line_total, 0);
    const taxRate = payload.tax_rate ?? existing.tax_rate;
    const tax = Math.round(subtotal * taxRate) / 100;
    const total = subtotal + tax;
    const depositPercent = payload.deposit_percent ?? existing.deposit_percent;

    const nextMilestones = payload.milestones
      ? payload.milestones.map((ms, idx) => ({
          id: `ms-${Date.now()}-${idx}`,
          title: ms.title,
          due_offset: ms.due_offset ?? '',
          percentage: ms.percentage,
          amount: Math.round((total * ms.percentage) / 100),
          paid: idx === 0 && existing.deposit_paid,
        }))
      : existing.milestones;

    return normalizeProposal({
      ...existing,
      title: payload.title ?? existing.title,
      client_name: payload.client_name ?? existing.client_name,
      client_company: payload.client_company ?? existing.client_company,
      client_email: payload.client_email ?? existing.client_email,
      currency: payload.currency ?? existing.currency,
      executive_summary: payload.executive_summary ?? existing.executive_summary,
      source_notes: payload.notes ?? existing.source_notes,
      deliverables: payload.deliverables ?? existing.deliverables,
      tax_rate: taxRate,
      tax,
      subtotal,
      total,
      deposit_percent: depositPercent,
      deposit_amount: Math.round((total * depositPercent) / 100),
      validity_days: payload.validity_days ?? existing.validity_days,
      line_items: nextLineItems,
      milestones: nextMilestones,
      version: existing.version + 1,
      updated_at: new Date().toISOString(),
    });
  }

  private upsertLocalProposal(proposal: Proposal): void {
    const current = this.proposals();
    const index = current.findIndex((p) => p.id === proposal.id);
    const next =
      index >= 0
        ? current.map((p) => (p.id === proposal.id ? proposal : p))
        : [proposal, ...current];
    this.proposals.set(next);
    this.saveLocalProposals(next);
  }

  private loadLocalProposals(): Proposal[] {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        return SEED_PROPOSALS;
      }
      const parsed: unknown = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) {
        return parsed.map((item) => normalizeProposal(asRecord(item)));
      }
      return SEED_PROPOSALS;
    } catch {
      return SEED_PROPOSALS;
    }
  }

  private saveLocalProposals(items: Proposal[]): void {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
    } catch {
      // Ignore storage quota errors in private browsing
    }
  }

  private buildLocalProposal(payload: GenerateProposalPayload): Proposal {
    const notes = (payload.notes || payload.call_notes || '').trim();
    const lang = payload.lang ?? payload.language ?? 'fr';
    const isEn = lang === 'en';
    const baseRate =
      payload.currency === 'XAF' || payload.currency === 'XOF'
        ? 450000
        : payload.currency === 'USD'
          ? 1200
          : 980;

    const lineItems: Array<Partial<LineItem>> = isEn
      ? [
          {
            id: `li-${Date.now()}-1`,
            title: 'Discovery, Technical Architecture & UX Blueprint',
            description:
              'Stakeholder alignment, scope decomposition, interactive wireframes, and API contracts.',
            quantity: 5,
            unit_price: baseRate,
            line_total: 5 * baseRate,
          },
          {
            id: `li-${Date.now()}-2`,
            title: 'Core Product Engineering & Integrations',
            description:
              'Iterative sprint delivery of core workflows, automated tests, and third-party connectors.',
            quantity: 14,
            unit_price: baseRate,
            line_total: 14 * baseRate,
          },
          {
            id: `li-${Date.now()}-3`,
            title: 'QA Hardening, Deployment & Team Handover',
            description:
              'Staging UAT, performance tuning, documentation, and production launch support.',
            quantity: 6,
            unit_price: baseRate,
            line_total: 6 * baseRate,
          },
        ]
      : [
          {
            id: `li-${Date.now()}-1`,
            title: 'Cadrage Stratégique, Audit UX & Architecture',
            description:
              'Alignement métier, maquettes haute fidélité, spécifications techniques et plan de livraison.',
            quantity: 5,
            unit_price: baseRate,
            line_total: 5 * baseRate,
          },
          {
            id: `li-${Date.now()}-2`,
            title: 'Développement Produit & Intégrations API',
            description:
              'Implémentation itérative des parcours clés, design system et connexions SI existantes.',
            quantity: 14,
            unit_price: baseRate,
            line_total: 14 * baseRate,
          },
          {
            id: `li-${Date.now()}-3`,
            title: 'Recette QA, Mise en Production & Passation',
            description:
              'Validation staging, sécurisation, instrumentation analytique et formation des équipes.',
            quantity: 6,
            unit_price: baseRate,
            line_total: 6 * baseRate,
          },
        ];

    const subtotal = lineItems.reduce((sum, item) => sum + (item.line_total ?? 0), 0);
    const depositAmount = Math.round(subtotal * 0.3);
    const midAmount = Math.round(subtotal * 0.4);
    const finalAmount = subtotal - depositAmount - midAmount;

    const milestones: Array<Partial<Milestone>> = [
      {
        id: `ms-${Date.now()}-1`,
        title: isEn ? 'Kickoff Deposit (30%)' : 'Acompte de lancement (30%)',
        percentage: 30,
        amount: depositAmount,
        due_offset: isEn ? 'Upon e-signature' : 'À la signature électronique',
        paid: false,
      },
      {
        id: `ms-${Date.now()}-2`,
        title: isEn ? 'Beta Staging Delivery (40%)' : 'Livraison Beta & Recette (40%)',
        percentage: 40,
        amount: midAmount,
        due_offset: isEn ? 'End of Week 4 review' : 'Validation staging Semaine 4',
        paid: false,
      },
      {
        id: `ms-${Date.now()}-3`,
        title: isEn ? 'Production Handover (30%)' : 'Solde Mise en Production (30%)',
        percentage: 30,
        amount: finalAmount,
        due_offset: isEn ? 'Go-live & handover (Week 6)' : 'Mise en ligne & passation (Semaine 6)',
        paid: false,
      },
    ];

    const weeksMatch = notes.match(/(\d+)\s*(sem|week)/i);
    const timelineWeeks = weeksMatch ? Math.max(2, Math.min(16, Number(weeksMatch[1]))) : 6;
    const nextSeq = String(this.proposals().length + 18).padStart(3, '0');
    const validDate = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);

    return normalizeProposal({
      id: `prop-${Date.now()}`,
      reference: `CL-2026-${nextSeq}`,
      title: isEn
        ? `${payload.client_company} — Digital Product Acceleration`
        : `${payload.client_company} — Accélération Produit & Déploiement`,
      client_name: payload.client_name.trim(),
      client_company: payload.client_company.trim(),
      client_email:
        payload.client_email.trim() ||
        `contact@${payload.client_company.toLowerCase().replace(/[^a-z0-9]/g, '')}.com`,
      agency_name: 'CloseAI Studio',
      currency: payload.currency,
      status: 'DRAFT',
      executive_summary: isEn
        ? `Following our discovery session with ${payload.client_name}, this proposal outlines a ${timelineWeeks}-week execution roadmap for ${payload.client_company} designed to eliminate operational bottlenecks and ship a measurable, production-ready release.`
        : `Suite à notre appel découverte avec ${payload.client_name}, cette proposition détaille une feuille de route de ${timelineWeeks} semaines pour ${payload.client_company} afin de lever les freins opérationnels identifiés et livrer une version production mesurable.`,
      pain_points: isEn
        ? [
            'Manual friction slowing down conversion and internal operations',
            'Fragmented tooling lacking real-time visibility for leadership',
            'Need for a predictable delivery timeline with clear milestones',
          ]
        : [
            'Frictions opérationnelles freinant la conversion et la productivité',
            'Outils fragmentés sans visibilité temps réel pour le pilotage',
            'Besoin d’un cadrage forfaitaire clair et de jalons sécurisés',
          ],
      deliverables: isEn
        ? [
            'End-to-end UX blueprint & modular component system',
            'Production-ready web application & API integrations',
            'Automated QA coverage, documentation & team handover',
          ]
        : [
            'Cadrage UX complet & design system modulaire',
            'Application web production-ready & intégrations API',
            'Recette QA, documentation technique & transfert de compétences',
          ],
      line_items: lineItems,
      milestones,
      subtotal,
      tax_rate: payload.tax_rate ?? 0,
      total: subtotal,
      deposit_percent: payload.deposit_percent ?? 30,
      deposit_amount: depositAmount,
      deposit_paid: false,
      deposit_paid_at: null,
      validity_days: payload.validity_days ?? 14,
      timeline_weeks: timelineWeeks,
      valid_until: validDate,
      created_at: new Date().toISOString(),
      source_notes: notes,
    });
  }
}
