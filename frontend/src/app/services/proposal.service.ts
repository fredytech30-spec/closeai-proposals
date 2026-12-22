import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import {
  Currency,
  DealStatus,
  GenerateProposalPayload,
  LineItem,
  Milestone,
  Proposal,
  SignProposalPayload,
} from '../models/proposal.model';

const API_BASE_URL = 'http://localhost:8000/api/proposals';
const STORAGE_KEY = 'closeai_angular_proposals_v1';

const SEED_PROPOSALS: Proposal[] = [
  {
    id: 'prop-2026-001',
    reference: 'CLS-2026-014',
    title: 'Plateforme Analytique Trésorerie & Onboarding B2B',
    client_name: 'Claire Delacroix',
    client_company: 'KronoPay SAS',
    client_email: 'c.delacroix@kronopay.io',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'paid',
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
        days: 5,
        daily_rate: 950,
        total: 4750,
      },
      {
        id: 'li-2',
        title: 'Design System & Interface Angular 19',
        description: 'Bibliothèque de composants Standalone, gestion Signals et état temps réel.',
        days: 14,
        daily_rate: 1050,
        total: 14700,
      },
      {
        id: 'li-3',
        title: 'Intégration API Django, Tests & Mise en Production',
        description: 'Connexion sécurisée, tests end-to-end, monitoring et passation équipe.',
        days: 9,
        daily_rate: 1050,
        total: 9450,
      },
    ],
    milestones: [
      {
        id: 'ms-1',
        label: 'Acompte de lancement (30%)',
        percentage: 30,
        amount: 8670,
        due_trigger: 'À la signature du devis',
        paid: true,
      },
      {
        id: 'ms-2',
        label: 'Jalon Beta & Recette (40%)',
        percentage: 40,
        amount: 11560,
        due_trigger: 'Validation environnement staging (Semaine 4)',
        paid: false,
      },
      {
        id: 'ms-3',
        label: 'Solde Mise en Production (30%)',
        percentage: 30,
        amount: 8670,
        due_trigger: 'Livraison finale & passation (Semaine 6)',
        paid: false,
      },
    ],
    subtotal: 28900,
    tax_rate: 0,
    total_amount: 28900,
    deposit_percentage: 30,
    deposit_amount: 8670,
    deposit_paid: true,
    deposit_paid_at: '2026-12-14T15:22:00Z',
    timeline_weeks: 6,
    valid_until: '2027-01-15',
    created_at: '2026-12-12T09:15:00Z',
    signed_by: 'Claire Delacroix',
    signed_role: 'VP Product, KronoPay SAS',
    signed_at: '2026-12-14T14:40:00Z',
    call_notes:
      "Refonte du tunnel d'onboarding bancaire et dashboard trésorerie temps réel sous 6 semaines.",
  },
  {
    id: 'prop-2026-002',
    reference: 'CLS-2026-015',
    title: 'AI Freight Support Triage Copilot & SLA Hub',
    client_name: 'Marcus Vance',
    client_company: 'Helios Logistics Inc.',
    client_email: 'mvance@helioslogistics.com',
    agency_name: 'CloseAI Studio',
    currency: 'USD',
    status: 'signed',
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
        days: 6,
        daily_rate: 1200,
        total: 7200,
      },
      {
        id: 'li-5',
        title: 'Copilot Backend & Zendesk/ERP Connectors',
        description: 'Django REST orchestration, webhook ingestion, and role-based audit logging.',
        days: 14,
        daily_rate: 1250,
        total: 17500,
      },
      {
        id: 'li-6',
        title: 'Supervisor Console & Production Hardening',
        description: 'Human-in-the-loop review workspace, SLA metrics, and security review.',
        days: 9,
        daily_rate: 1200,
        total: 10800,
      },
    ],
    milestones: [
      {
        id: 'ms-4',
        label: 'Kickoff Deposit (30%)',
        percentage: 30,
        amount: 10650,
        due_trigger: 'Upon proposal signature',
        paid: false,
      },
      {
        id: 'ms-5',
        label: 'Staging Pilot Delivery (40%)',
        percentage: 40,
        amount: 14200,
        due_trigger: 'End of Week 3 pilot sign-off',
        paid: false,
      },
      {
        id: 'ms-6',
        label: 'Production Handover (30%)',
        percentage: 30,
        amount: 10650,
        due_trigger: 'Go-live & team enablement (Week 5)',
        paid: false,
      },
    ],
    subtotal: 35500,
    tax_rate: 0,
    total_amount: 35500,
    deposit_percentage: 30,
    deposit_amount: 10650,
    deposit_paid: false,
    deposit_paid_at: null,
    timeline_weeks: 5,
    valid_until: '2027-01-20',
    created_at: '2026-12-16T16:30:00Z',
    signed_by: 'Marcus Vance',
    signed_role: 'Chief Operating Officer',
    signed_at: '2026-12-18T11:05:00Z',
    call_notes:
      'Internal AI triage & response copilot for 1,800 weekly freight exception tickets, 5 weeks.',
  },
  {
    id: 'prop-2026-003',
    reference: 'CLS-2026-016',
    title: 'Portail Commandes B2B & Encaissement Mobile',
    client_name: 'Aminata Diallo',
    client_company: 'Teranga Distribution',
    client_email: 'a.diallo@terangadist.sn',
    agency_name: 'CloseAI Studio',
    currency: 'XOF',
    status: 'viewed',
    executive_summary:
      'Digitalisation du réseau de 450 points de vente avec prise de commande B2B autonome, réconciliation Wave & Orange Money et pilotage des stocks en temps réel.',
    pain_points: [
      '18% d’erreurs de facturation liées aux commandes prises sur WhatsApp/Excel',
      'Ruptures de stock fréquentes sur les références à forte rotation',
      'Délais de rapprochement bancaire et mobile money de 5 jours',
    ],
    deliverables: [
      'Portail Distributeurs Mobile-First (catalogue, tarifs négociés, suivi livraison)',
      'Intégration paiements Wave Business & Orange Money avec reçus automatiques',
      'Tableau de bord Direction (marges, encours, alertes réassort)',
    ],
    line_items: [
      {
        id: 'li-7',
        title: 'Cadrage Métier, UX Mobile-First & Modèle Données',
        description: 'Ateliers terrain distributeurs, maquettes interactives et architecture API.',
        days: 6,
        daily_rate: 450000,
        total: 2700000,
      },
      {
        id: 'li-8',
        title: 'Développement Portail B2B & Back-office Stocks',
        description: 'Catalogue temps réel, gestion remises paliers et génération factures PDF.',
        days: 18,
        daily_rate: 450000,
        total: 8100000,
      },
      {
        id: 'li-9',
        title: 'Connecteurs Wave / Orange Money & Déploiement Pilote',
        description: 'Webhooks paiement, réconciliation comptable et formation équipe commerciale.',
        days: 8,
        daily_rate: 450000,
        total: 3600000,
      },
    ],
    milestones: [
      {
        id: 'ms-7',
        label: 'Acompte de démarrage (30%)',
        percentage: 30,
        amount: 4320000,
        due_trigger: 'À la signature du contrat',
        paid: false,
      },
      {
        id: 'ms-8',
        label: 'Recette Pilote 50 Boutiques (40%)',
        percentage: 40,
        amount: 5760000,
        due_trigger: 'Validation pilote Semaine 5',
        paid: false,
      },
      {
        id: 'ms-9',
        label: 'Déploiement National (30%)',
        percentage: 30,
        amount: 4320000,
        due_trigger: 'Mise en production complète Semaine 8',
        paid: false,
      },
    ],
    subtotal: 14400000,
    tax_rate: 0,
    total_amount: 14400000,
    deposit_percentage: 30,
    deposit_amount: 4320000,
    deposit_paid: false,
    deposit_paid_at: null,
    timeline_weeks: 8,
    valid_until: '2027-01-25',
    created_at: '2026-12-19T10:00:00Z',
    signed_by: null,
    signed_role: null,
    signed_at: null,
    call_notes:
      'Portail B2B pour 450 points de vente avec paiement Wave & Orange Money et tableau de bord stocks.',
  },
  {
    id: 'prop-2026-004',
    reference: 'CLS-2026-017',
    title: 'Refonte E-Commerce Headless & Configurateur 3D',
    client_name: 'Julien Mercier',
    client_company: 'Maison Verre & Bois',
    client_email: 'j.mercier@verrebois.fr',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'sent',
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
        days: 5,
        daily_rate: 900,
        total: 4500,
      },
      {
        id: 'li-11',
        title: 'Développement Vitrine Headless & Moteur Devis',
        description: 'Frontend performant, panier hybride standard/sur-mesure et paiement Stripe.',
        days: 15,
        daily_rate: 950,
        total: 14250,
      },
    ],
    milestones: [
      {
        id: 'ms-10',
        label: 'Acompte de lancement (30%)',
        percentage: 30,
        amount: 5625,
        due_trigger: 'À la signature',
        paid: false,
      },
      {
        id: 'ms-11',
        label: 'Validation Staging (40%)',
        percentage: 40,
        amount: 7500,
        due_trigger: 'Semaine 4',
        paid: false,
      },
      {
        id: 'ms-12',
        label: 'Mise en ligne (30%)',
        percentage: 30,
        amount: 5625,
        due_trigger: 'Semaine 6',
        paid: false,
      },
    ],
    subtotal: 18750,
    tax_rate: 0,
    total_amount: 18750,
    deposit_percentage: 30,
    deposit_amount: 5625,
    deposit_paid: false,
    deposit_paid_at: null,
    timeline_weeks: 6,
    valid_until: '2027-01-28',
    created_at: '2026-12-20T14:20:00Z',
    signed_by: null,
    signed_role: null,
    signed_at: null,
    call_notes: 'Refonte boutique headless et configurateur mobilier sur-mesure.',
  },
];

@Injectable({ providedIn: 'root' })
export class ProposalService {
  private readonly http = inject(HttpClient);

  readonly proposals = signal<Proposal[]>(this.loadLocalProposals());
  readonly loading = signal<boolean>(false);
  readonly error = signal<string | null>(null);
  readonly backendConnected = signal<boolean>(false);

  async fetchProposals(): Promise<void> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const response = await firstValueFrom(
        this.http.get<unknown>(`${API_BASE_URL}/`)
      );
      const list = this.extractProposalList(response);
      this.backendConnected.set(true);
      if (list.length > 0) {
        this.proposals.set(list);
        this.saveLocalProposals(list);
      }
    } catch {
      this.backendConnected.set(false);
      // Seamless local fallback: keep seeded / persisted local proposals
      const local = this.loadLocalProposals();
      this.proposals.set(local);
    } finally {
      this.loading.set(false);
    }
  }

  async generateProposal(payload: GenerateProposalPayload): Promise<Proposal> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const response = await firstValueFrom(
        this.http.post<unknown>(`${API_BASE_URL}/generate/`, {
          client_name: payload.client_name,
          client_company: payload.client_company,
          client_email: payload.client_email,
          currency: payload.currency,
          call_notes: payload.call_notes,
          language: payload.language,
        })
      );
      const created = this.normalizeProposal(this.extractSingleObject(response));
      this.backendConnected.set(true);
      this.upsertLocalProposal(created);
      return created;
    } catch {
      this.backendConnected.set(false);
      const generated = this.buildLocalProposal(payload);
      this.upsertLocalProposal(generated);
      return generated;
    } finally {
      this.loading.set(false);
    }
  }

  async signProposal(id: string, payload: SignProposalPayload): Promise<Proposal> {
    this.loading.set(true);
    this.error.set(null);

    try {
      const response = await firstValueFrom(
        this.http.post<unknown>(`${API_BASE_URL}/${id}/sign/`, {
          signed_by: payload.signed_by,
          signed_role: payload.signed_role,
        })
      );
      const updated = this.normalizeProposal(this.extractSingleObject(response));
      this.backendConnected.set(true);
      this.upsertLocalProposal(updated);
      return updated;
    } catch {
      this.backendConnected.set(false);
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const updated: Proposal = {
        ...existing,
        status: existing.deposit_paid ? 'paid' : 'signed',
        signed_by: payload.signed_by.trim(),
        signed_role: payload.signed_role.trim() || 'Authorized Signatory',
        signed_at: new Date().toISOString(),
      };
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
      const response = await firstValueFrom(
        this.http.post<unknown>(`${API_BASE_URL}/${id}/pay-deposit/`, {})
      );
      const updated = this.normalizeProposal(this.extractSingleObject(response));
      this.backendConnected.set(true);
      this.upsertLocalProposal(updated);
      return updated;
    } catch {
      this.backendConnected.set(false);
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const updatedMilestones = existing.milestones.map((m, idx) =>
        idx === 0 ? { ...m, paid: true } : m
      );
      const updated: Proposal = {
        ...existing,
        status: 'paid',
        deposit_paid: true,
        deposit_paid_at: new Date().toISOString(),
        milestones: updatedMilestones,
      };
      this.upsertLocalProposal(updated);
      return updated;
    } finally {
      this.loading.set(false);
    }
  }

  async updateStatus(id: string, status: DealStatus): Promise<Proposal> {
    try {
      const response = await firstValueFrom(
        this.http.patch<unknown>(`${API_BASE_URL}/${id}/status/`, { status })
      );
      const updated = this.normalizeProposal(this.extractSingleObject(response));
      this.backendConnected.set(true);
      this.upsertLocalProposal(updated);
      return updated;
    } catch {
      const existing = this.proposals().find((p) => p.id === id);
      if (!existing) {
        throw new Error('Proposal not found');
      }
      const updated: Proposal = { ...existing, status };
      this.upsertLocalProposal(updated);
      return updated;
    }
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
        return parsed.map((item) => this.normalizeProposal(this.asRecord(item)));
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
    const notes = payload.call_notes.trim();
    const isEn = payload.language === 'en';
    const baseRate =
      payload.currency === 'XOF' ? 450000 : payload.currency === 'USD' ? 1200 : 980;

    const lineItems: LineItem[] = isEn
      ? [
          {
            id: `li-${Date.now()}-1`,
            title: 'Discovery, Technical Architecture & UX Blueprint',
            description:
              'Stakeholder alignment, scope decomposition, interactive wireframes, and API contracts.',
            days: 5,
            daily_rate: baseRate,
            total: 5 * baseRate,
          },
          {
            id: `li-${Date.now()}-2`,
            title: 'Core Product Engineering & Integrations',
            description:
              'Iterative sprint delivery of core workflows, automated tests, and third-party connectors.',
            days: 14,
            daily_rate: baseRate,
            total: 14 * baseRate,
          },
          {
            id: `li-${Date.now()}-3`,
            title: 'QA Hardening, Deployment & Team Handover',
            description:
              'Staging UAT, performance tuning, documentation, and production launch support.',
            days: 6,
            daily_rate: baseRate,
            total: 6 * baseRate,
          },
        ]
      : [
          {
            id: `li-${Date.now()}-1`,
            title: 'Cadrage Stratégique, Audit UX & Architecture',
            description:
              'Alignement métier, maquettes haute fidélité, spécifications techniques et plan de livraison.',
            days: 5,
            daily_rate: baseRate,
            total: 5 * baseRate,
          },
          {
            id: `li-${Date.now()}-2`,
            title: 'Développement Produit & Intégrations API',
            description:
              'Implémentation itérative des parcours clés, design system et connexions SI existantes.',
            days: 14,
            daily_rate: baseRate,
            total: 14 * baseRate,
          },
          {
            id: `li-${Date.now()}-3`,
            title: 'Recette QA, Mise en Production & Passation',
            description:
              'Validation staging, sécurisation, instrumentation analytique et formation des équipes.',
            days: 6,
            daily_rate: baseRate,
            total: 6 * baseRate,
          },
        ];

    const subtotal = lineItems.reduce((sum, item) => sum + item.total, 0);
    const depositAmount = Math.round(subtotal * 0.3);
    const midAmount = Math.round(subtotal * 0.4);
    const finalAmount = subtotal - depositAmount - midAmount;

    const milestones: Milestone[] = [
      {
        id: `ms-${Date.now()}-1`,
        label: isEn ? 'Kickoff Deposit (30%)' : 'Acompte de lancement (30%)',
        percentage: 30,
        amount: depositAmount,
        due_trigger: isEn ? 'Upon e-signature' : 'À la signature électronique',
        paid: false,
      },
      {
        id: `ms-${Date.now()}-2`,
        label: isEn ? 'Beta Staging Delivery (40%)' : 'Livraison Beta & Recette (40%)',
        percentage: 40,
        amount: midAmount,
        due_trigger: isEn ? 'End of Week 4 review' : 'Validation staging Semaine 4',
        paid: false,
      },
      {
        id: `ms-${Date.now()}-3`,
        label: isEn ? 'Production Handover (30%)' : 'Solde Mise en Production (30%)',
        percentage: 30,
        amount: finalAmount,
        due_trigger: isEn ? 'Go-live & handover (Week 6)' : 'Mise en ligne & passation (Semaine 6)',
        paid: false,
      },
    ];

    const weeksMatch = notes.match(/(\d+)\s*(sem|week)/i);
    const timelineWeeks = weeksMatch ? Math.max(2, Math.min(16, Number(weeksMatch[1]))) : 6;

    const nextSeq = String(this.proposals().length + 18).padStart(3, '0');
    const validDate = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10);

    return {
      id: `prop-${Date.now()}`,
      reference: `CLS-2026-${nextSeq}`,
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
      status: 'sent',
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
      tax_rate: 0,
      total_amount: subtotal,
      deposit_percentage: 30,
      deposit_amount: depositAmount,
      deposit_paid: false,
      deposit_paid_at: null,
      timeline_weeks: timelineWeeks,
      valid_until: validDate,
      created_at: new Date().toISOString(),
      signed_by: null,
      signed_role: null,
      signed_at: null,
      call_notes: notes,
    };
  }

  private extractProposalList(response: unknown): Proposal[] {
    if (Array.isArray(response)) {
      return response.map((item) => this.normalizeProposal(this.asRecord(item)));
    }
    const obj = this.asRecord(response);
    const nested = obj['proposals'] ?? obj['results'] ?? obj['data'];
    if (Array.isArray(nested)) {
      return nested.map((item) => this.normalizeProposal(this.asRecord(item)));
    }
    return [];
  }

  private extractSingleObject(response: unknown): Record<string, unknown> {
    const obj = this.asRecord(response);
    if (obj['proposal'] && typeof obj['proposal'] === 'object') {
      return this.asRecord(obj['proposal']);
    }
    return obj;
  }

  private normalizeProposal(raw: Record<string, unknown>): Proposal {
    const currencyRaw = String(raw['currency'] ?? 'EUR').toUpperCase();
    const currency: Currency =
      currencyRaw === 'USD' || currencyRaw === 'XOF' ? currencyRaw : 'EUR';

    const statusRaw = String(raw['status'] ?? 'draft').toLowerCase();
    const validStatuses: DealStatus[] = ['draft', 'sent', 'viewed', 'signed', 'paid'];
    const status: DealStatus = validStatuses.includes(statusRaw as DealStatus)
      ? (statusRaw as DealStatus)
      : 'draft';

    const rawItems = raw['line_items'] ?? raw['lineItems'];
    const lineItems: LineItem[] = Array.isArray(rawItems)
      ? rawItems.map((item, idx) => {
          const rec = this.asRecord(item);
          const days = this.asNumber(rec['days'] ?? rec['quantity'], 1);
          const rate = this.asNumber(rec['daily_rate'] ?? rec['dailyRate'] ?? rec['unit_price'], 0);
          const total = this.asNumber(rec['total'] ?? rec['amount'], days * rate);
          return {
            id: String(rec['id'] ?? `li-${idx}`),
            title: String(rec['title'] ?? rec['name'] ?? 'Prestation'),
            description: String(rec['description'] ?? ''),
            days,
            daily_rate: rate,
            total,
          };
        })
      : [];

    const subtotal = this.asNumber(
      raw['subtotal'] ?? raw['total_amount'] ?? raw['totalAmount'],
      lineItems.reduce((sum, item) => sum + item.total, 0)
    );
    const totalAmount = this.asNumber(raw['total_amount'] ?? raw['totalAmount'], subtotal);
    const depositPct = this.asNumber(raw['deposit_percentage'] ?? raw['depositPercentage'], 30);
    const depositAmount = this.asNumber(
      raw['deposit_amount'] ?? raw['depositAmount'],
      Math.round((totalAmount * depositPct) / 100)
    );
    const depositPaid = Boolean(raw['deposit_paid'] ?? raw['depositPaid'] ?? status === 'paid');

    const rawMilestones = raw['milestones'];
    const milestones: Milestone[] = Array.isArray(rawMilestones)
      ? rawMilestones.map((m, idx) => {
          const rec = this.asRecord(m);
          const pct = this.asNumber(rec['percentage'], idx === 1 ? 40 : 30);
          return {
            id: String(rec['id'] ?? `ms-${idx}`),
            label: String(rec['label'] ?? rec['title'] ?? `Jalon ${idx + 1}`),
            percentage: pct,
            amount: this.asNumber(rec['amount'], Math.round((totalAmount * pct) / 100)),
            due_trigger: String(rec['due_trigger'] ?? rec['dueTrigger'] ?? rec['due'] ?? ''),
            paid: Boolean(rec['paid'] ?? (idx === 0 && depositPaid)),
          };
        })
      : [
          {
            id: 'ms-default-1',
            label: 'Acompte (30%)',
            percentage: 30,
            amount: Math.round(totalAmount * 0.3),
            due_trigger: 'À la signature',
            paid: depositPaid,
          },
          {
            id: 'ms-default-2',
            label: 'Livraison Beta (40%)',
            percentage: 40,
            amount: Math.round(totalAmount * 0.4),
            due_trigger: 'Validation staging',
            paid: false,
          },
          {
            id: 'ms-default-3',
            label: 'Solde Final (30%)',
            percentage: 30,
            amount: totalAmount - Math.round(totalAmount * 0.3) - Math.round(totalAmount * 0.4),
            due_trigger: 'Mise en production',
            paid: false,
          },
        ];

    return {
      id: String(raw['id'] ?? `prop-${Date.now()}`),
      reference: String(raw['reference'] ?? `CLS-${String(raw['id'] ?? '001').slice(0, 6).toUpperCase()}`),
      title: String(raw['title'] ?? 'Proposition Commerciale'),
      client_name: String(raw['client_name'] ?? raw['clientName'] ?? 'Client'),
      client_company: String(raw['client_company'] ?? raw['clientCompany'] ?? 'Entreprise'),
      client_email: String(raw['client_email'] ?? raw['clientEmail'] ?? ''),
      agency_name: String(raw['agency_name'] ?? raw['agencyName'] ?? 'CloseAI Studio'),
      currency,
      status,
      executive_summary: String(raw['executive_summary'] ?? raw['executiveSummary'] ?? ''),
      pain_points: this.asStringArray(raw['pain_points'] ?? raw['painPoints']),
      deliverables: this.asStringArray(raw['deliverables']),
      line_items: lineItems,
      milestones,
      subtotal,
      tax_rate: this.asNumber(raw['tax_rate'] ?? raw['taxRate'], 0),
      total_amount: totalAmount,
      deposit_percentage: depositPct,
      deposit_amount: depositAmount,
      deposit_paid: depositPaid,
      deposit_paid_at: this.asNullableString(raw['deposit_paid_at'] ?? raw['depositPaidAt']),
      timeline_weeks: this.asNumber(raw['timeline_weeks'] ?? raw['timelineWeeks'], 6),
      valid_until: String(
        raw['valid_until'] ??
          raw['validUntil'] ??
          new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10)
      ),
      created_at: String(raw['created_at'] ?? raw['createdAt'] ?? new Date().toISOString()),
      signed_by: this.asNullableString(raw['signed_by'] ?? raw['signedBy']),
      signed_role: this.asNullableString(raw['signed_role'] ?? raw['signedRole']),
      signed_at: this.asNullableString(raw['signed_at'] ?? raw['signedAt']),
      call_notes: String(raw['call_notes'] ?? raw['callNotes'] ?? ''),
    };
  }

  private asRecord(value: unknown): Record<string, unknown> {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      return value as Record<string, unknown>;
    }
    return {};
  }

  private asNumber(value: unknown, fallback: number): number {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  private asNullableString(value: unknown): string | null {
    if (value === null || value === undefined || value === '') {
      return null;
    }
    return String(value);
  }

  private asStringArray(value: unknown): string[] {
    if (!Array.isArray(value)) {
      return [];
    }
    return value.map((item) => String(item)).filter((item) => item.trim().length > 0);
  }
}
