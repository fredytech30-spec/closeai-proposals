export type BackendProposalStatus = 'DRAFT' | 'SENT' | 'SIGNED' | 'DEPOSIT_PAID';

export type DealStatus = 'draft' | 'sent' | 'viewed' | 'signed' | 'paid';

export type ApiCurrency = 'EUR' | 'USD' | 'XAF';
export type Currency = ApiCurrency | 'XOF';

export type Locale = 'fr' | 'en';

export type FollowUpTone = 'consultative' | 'executive' | 'urgent';

export type ProposalEventType =
  | 'CREATED'
  | 'UPDATED'
  | 'SENT'
  | 'VIEWED'
  | 'SIGNED'
  | 'DEPOSIT_PAID'
  | 'DUPLICATED'
  | 'FOLLOW_UP';

export interface LineItem {
  id: string;
  title: string;
  description: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  // UI-friendly aliases kept in sync with quantity / unit_price / line_total
  days: number;
  daily_rate: number;
  total: number;
}

export interface LineItemInput {
  title: string;
  description?: string;
  quantity?: number;
  unit_price?: number;
  days?: number;
  daily_rate?: number;
}

export interface Milestone {
  id: string;
  title: string;
  due_offset: string;
  percentage: number;
  amount: number;
  // UI-friendly aliases kept in sync with title / due_offset
  label: string;
  due_trigger: string;
  paid: boolean;
}

export interface MilestoneInput {
  title: string;
  due_offset?: string;
  percentage: number;
}

export interface Proposal {
  id: string;
  reference: string;
  title: string;
  client_name: string;
  client_company: string;
  client_email: string;
  agency_name: string;
  currency: Currency;
  status: DealStatus;
  backend_status: BackendProposalStatus;
  executive_summary: string;
  pain_points: string[];
  deliverables: string[];
  line_items: LineItem[];
  milestones: Milestone[];
  subtotal: number;
  tax_rate: number;
  tax: number;
  total: number;
  total_amount: number;
  deposit_percent: number;
  deposit_percentage: number;
  deposit_amount: number;
  deposit_paid: boolean;
  deposit_paid_at: string | null;
  validity_days: number;
  expires_at: string | null;
  timeline_weeks: number;
  valid_until: string;
  sent_at: string | null;
  created_at: string;
  updated_at: string | null;
  signed_by: string | null;
  signed_by_name: string;
  signed_role: string | null;
  signed_at: string | null;
  signature_image: string;
  signature_hash: string;
  signed_ip: string | null;
  view_count: number;
  last_viewed_at: string | null;
  version: number;
  source_notes: string;
  call_notes: string;
  public_token: string | null;
  events_count: number;
  engine?: 'deterministic' | 'groq';
}

export interface GenerateProposalPayload {
  client_name: string;
  client_company: string;
  client_email: string;
  currency: Currency;
  notes: string;
  lang: Locale;
  // Optional overrides supported by Django /api/proposals/generate/
  tax_rate?: number;
  deposit_percent?: number;
  validity_days?: number;
  // Legacy UI aliases accepted during transition
  call_notes?: string;
  language?: Locale;
}

export interface PatchProposalPayload {
  expected_version?: number;
  title?: string;
  client_name?: string;
  client_company?: string;
  client_email?: string;
  currency?: Currency;
  executive_summary?: string;
  notes?: string;
  deliverables?: string[];
  tax_rate?: number;
  deposit_percent?: number;
  validity_days?: number;
  line_items?: LineItemInput[];
  milestones?: MilestoneInput[];
}

export interface SignProposalPayload {
  signerName?: string;
  signatureImage?: string;
  // Legacy UI fields kept optional for backwards compatibility
  signed_by?: string;
  signed_role?: string;
}

export interface ProposalFilters {
  status?: string;
  currency?: string;
  q?: string;
}

export interface ProposalListResponse {
  proposals: Proposal[];
  count: number;
  filters: {
    status: string | null;
    currency: string | null;
    q: string | null;
  };
}

export interface ProposalEventRecord {
  id: string;
  proposal_id: string;
  event_type: ProposalEventType;
  actor: string;
  ip_address: string | null;
  payload: Record<string, unknown>;
  created_at: string | null;
}

export interface ProposalEventsResponse {
  proposal_id: string;
  reference: string;
  count: number;
  total_count: number;
  events: ProposalEventRecord[];
}

export interface FollowUpRequest {
  tone?: FollowUpTone;
  lang?: Locale;
  customContext?: string;
  publicUrl?: string;
}

export interface FollowUpResponse {
  proposal_id: string;
  reference: string;
  status: BackendProposalStatus;
  events_count: number;
  tone: FollowUpTone;
  lang: Locale;
  subject: string;
  body: string;
  call_to_action: string;
  engine: 'deterministic' | 'groq';
}

export interface ProposalAnalyticsResponse {
  filters: {
    status: string | null;
    currency: string | null;
    q: string | null;
  };
  summary: {
    total_proposals: number;
    draft_count: number;
    sent_count: number;
    signed_count: number;
    deposit_paid_count: number;
    sent_or_beyond_count: number;
    signed_or_beyond_count: number;
    signature_rate_percent: number;
    deposit_conversion_percent: number;
    win_rate_percent: number;
  };
  engagement: {
    total_views: number;
    viewed_proposals_count: number;
    avg_views_per_proposal: number;
    total_events: number;
  };
  weights: Record<string, number>;
  by_status: Array<Record<string, unknown>>;
  by_currency: Record<string, Record<string, unknown>>;
}

export interface HealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  database: 'ok' | 'unavailable';
  timestamp: string;
}

export interface ApiErrorEnvelope {
  error: string;
  code: string;
  status: number;
  details: Record<string, unknown>;
}

export interface SampleCallPreset {
  id: string;
  label: string;
  tag: string;
  client_name: string;
  client_company: string;
  client_email: string;
  currency: Currency;
  call_notes: string;
}

export const SAMPLE_CALL_NOTES: SampleCallPreset[] = [
  {
    id: 'fintech-revamp',
    label: 'Refonte SaaS B2B & Onboarding',
    tag: 'EUR · 6 sem.',
    client_name: 'Claire Delacroix',
    client_company: 'KronoPay SAS',
    client_email: 'c.delacroix@kronopay.io',
    currency: 'EUR',
    call_notes:
      "Appel découverte avec Claire (VP Product, KronoPay). Leur SaaS de trésorerie B2B perd 42% des prospects pendant l'onboarding bancaire. Objectif : refonte complète du parcours d'activation + design system Angular/Figma + dashboard temps réel connecté à leur API Django. Budget validé autour de 28 000 € - 32 000 € HT. Livraison souhaitée sous 6 semaines avant leur levée Série A. Acompte 30% à la signature, 40% à la recette beta, 30% en production.",
  },
  {
    id: 'ai-support-copilot',
    label: 'Copilote IA Support & CRM',
    tag: 'USD · 5 sem.',
    client_name: 'Marcus Vance',
    client_company: 'Helios Logistics Inc.',
    client_email: 'mvance@helioslogistics.com',
    currency: 'USD',
    call_notes:
      'Discovery call with Marcus (COO at Helios Logistics). Support team handles 1,800 freight exception tickets/week manually across Zendesk and their ERP. They need an internal AI triage & response copilot with human-in-the-loop approval, SLA analytics dashboard, and audit logs. Target budget $36,000, timeline 5 weeks. Key stakeholders want SOC2-ready architecture and clear 30/40/30 milestone billing.',
  },
  {
    id: 'mobile-commerce-wa',
    label: 'Portail Distributeurs & Paiement Mobile',
    tag: 'XAF · 8 sem.',
    client_name: 'Aminata Diallo',
    client_company: 'Teranga Distribution',
    client_email: 'a.diallo@terangadist.sn',
    currency: 'XAF',
    call_notes:
      "Entretien avec Aminata (DG, Teranga Distribution, Douala). Ils gèrent 450 points de vente via WhatsApp et fichiers Excel, ce qui génère 18% d'erreurs de facturation et des ruptures de stock. Besoin : portail B2B de prise de commande, intégration paiement Mobile Money, et tableau de bord marge/stock pour la direction. Enveloppe estimée 14 500 000 FCFA, déploiement pilote en 8 semaines.",
  },
];

export function toApiCurrency(currency: Currency | string | undefined): ApiCurrency {
  const upper = String(currency ?? 'EUR').trim().toUpperCase();
  if (upper === 'USD') {
    return 'USD';
  }
  if (upper === 'XAF' || upper === 'XOF') {
    return 'XAF';
  }
  return 'EUR';
}

export function mapBackendStatusToDealStatus(
  rawStatus: unknown,
  options?: {
    depositPaid?: boolean;
    depositPaidAt?: string | null;
    viewCount?: number;
  }
): DealStatus {
  const normalized = String(rawStatus ?? 'DRAFT').trim().toUpperCase();

  if (
    normalized === 'DEPOSIT_PAID' ||
    normalized === 'PAID' ||
    options?.depositPaid ||
    Boolean(options?.depositPaidAt)
  ) {
    return 'paid';
  }
  if (normalized === 'SIGNED') {
    return 'signed';
  }
  if (normalized === 'VIEWED') {
    return 'viewed';
  }
  if (normalized === 'SENT') {
    return (options?.viewCount ?? 0) > 0 ? 'viewed' : 'sent';
  }
  return 'draft';
}

export function mapDealStatusToBackendStatus(status: DealStatus): BackendProposalStatus {
  switch (status) {
    case 'paid':
      return 'DEPOSIT_PAID';
    case 'signed':
      return 'SIGNED';
    case 'sent':
    case 'viewed':
      return 'SENT';
    case 'draft':
    default:
      return 'DRAFT';
  }
}

export function asRecord(value: unknown): Record<string, unknown> {
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return {};
}

function asFiniteNumber(value: unknown, fallback: number): number {
  if (value === null || value === undefined || value === '') {
    return fallback;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function asNullableString(value: unknown): string | null {
  if (value === null || value === undefined) {
    return null;
  }
  const str = String(value);
  return str.trim() === '' ? null : str;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.map((item) => String(item)).filter((item) => item.trim().length > 0);
}

export function normalizeLineItem(raw: unknown, index: number): LineItem {
  const rec = asRecord(raw);
  const quantity = asFiniteNumber(rec['quantity'] ?? rec['days'], 1);
  const unitPrice = asFiniteNumber(
    rec['unit_price'] ?? rec['unitPrice'] ?? rec['daily_rate'] ?? rec['dailyRate'],
    0
  );
  const lineTotal = asFiniteNumber(
    rec['line_total'] ?? rec['lineTotal'] ?? rec['total'] ?? rec['amount'],
    Math.round(quantity * unitPrice * 100) / 100
  );

  return {
    id: String(rec['id'] ?? `li-${index}`),
    title: String(rec['title'] ?? rec['name'] ?? 'Prestation'),
    description: String(rec['description'] ?? ''),
    quantity,
    unit_price: unitPrice,
    line_total: lineTotal,
    days: quantity,
    daily_rate: unitPrice,
    total: lineTotal,
  };
}

export function normalizeMilestone(
  raw: unknown,
  index: number,
  totalAmount: number,
  depositPaid: boolean
): Milestone {
  const rec = asRecord(raw);
  const percentage = asFiniteNumber(rec['percentage'], index === 1 ? 40 : 30);
  const title = String(rec['title'] ?? rec['label'] ?? `Jalon ${index + 1}`);
  const dueOffset = String(
    rec['due_offset'] ?? rec['dueOffset'] ?? rec['due_trigger'] ?? rec['dueTrigger'] ?? rec['due'] ?? ''
  );
  const amount = asFiniteNumber(rec['amount'], Math.round((totalAmount * percentage) / 100));
  const paid = Boolean(rec['paid'] ?? (index === 0 && depositPaid));

  return {
    id: String(rec['id'] ?? `ms-${index}`),
    title,
    due_offset: dueOffset,
    percentage,
    amount,
    label: title,
    due_trigger: dueOffset,
    paid,
  };
}

export function normalizeProposal(raw: Record<string, unknown>): Proposal {
  const currencyRaw = String(raw['currency'] ?? 'EUR').trim().toUpperCase();
  const currency: Currency =
    currencyRaw === 'USD' || currencyRaw === 'XAF' || currencyRaw === 'XOF'
      ? (currencyRaw as Currency)
      : 'EUR';

  const rawItems = raw['line_items'] ?? raw['lineItems'];
  const lineItems: LineItem[] = Array.isArray(rawItems)
    ? rawItems.map((item, idx) => normalizeLineItem(item, idx))
    : [];

  const subtotal = asFiniteNumber(
    raw['subtotal'],
    lineItems.reduce((sum, item) => sum + item.line_total, 0)
  );
  const taxRate = asFiniteNumber(raw['tax_rate'] ?? raw['taxRate'], 0);
  const tax = asFiniteNumber(raw['tax'], Math.round(subtotal * taxRate) / 100);
  const total = asFiniteNumber(
    raw['total'] ?? raw['total_amount'] ?? raw['totalAmount'],
    Math.round((subtotal + tax) * 100) / 100
  );

  const depositPercent = asFiniteNumber(
    raw['deposit_percent'] ?? raw['depositPercent'] ?? raw['deposit_percentage'],
    30
  );
  const depositAmount = asFiniteNumber(
    raw['deposit_amount'] ?? raw['depositAmount'],
    Math.round((total * depositPercent) / 100)
  );

  const depositPaidAt = asNullableString(raw['deposit_paid_at'] ?? raw['depositPaidAt']);
  const viewCount = asFiniteNumber(raw['view_count'] ?? raw['viewCount'], 0);
  const rawStatus = raw['status'] ?? raw['backend_status'] ?? 'DRAFT';
  const rawStatusUpper = String(rawStatus).trim().toUpperCase();
  const explicitDepositPaid = raw['deposit_paid'] ?? raw['depositPaid'];
  const depositPaid =
    explicitDepositPaid !== undefined && explicitDepositPaid !== null
      ? Boolean(explicitDepositPaid)
      : depositPaidAt !== null || rawStatusUpper === 'DEPOSIT_PAID' || rawStatusUpper === 'PAID';

  const status = mapBackendStatusToDealStatus(rawStatus, {
    depositPaid,
    depositPaidAt,
    viewCount,
  });
  const backendStatus = mapDealStatusToBackendStatus(status);

  const rawMilestones = raw['milestones'];
  const milestones: Milestone[] = Array.isArray(rawMilestones)
    ? rawMilestones.map((m, idx) => normalizeMilestone(m, idx, total, depositPaid || status === 'paid'))
    : [
        normalizeMilestone(
          {
            id: 'ms-default-1',
            title: 'Acompte (30%)',
            percentage: 30,
            due_offset: 'À la signature',
          },
          0,
          total,
          depositPaid || status === 'paid'
        ),
        normalizeMilestone(
          {
            id: 'ms-default-2',
            title: 'Livraison Beta (40%)',
            percentage: 40,
            due_offset: 'Validation staging',
          },
          1,
          total,
          false
        ),
        normalizeMilestone(
          {
            id: 'ms-default-3',
            title: 'Solde Final (30%)',
            percentage: 30,
            due_offset: 'Mise en production',
          },
          2,
          total,
          false
        ),
      ];

  const validityDays = asFiniteNumber(raw['validity_days'] ?? raw['validityDays'], 14);
  const expiresAt = asNullableString(raw['expires_at'] ?? raw['expiresAt']);
  const validUntil = String(
    raw['valid_until'] ??
      raw['validUntil'] ??
      (expiresAt ? expiresAt.slice(0, 10) : new Date(Date.now() + validityDays * 86400000).toISOString().slice(0, 10))
  );
  const timelineWeeks = asFiniteNumber(
    raw['timeline_weeks'] ?? raw['timelineWeeks'],
    Math.max(2, Math.round(validityDays / 3))
  );

  const signedByName = String(
    raw['signed_by_name'] ?? raw['signedByName'] ?? raw['signed_by'] ?? raw['signedBy'] ?? ''
  ).trim();
  const signedBy = signedByName || null;
  const sourceNotes = String(
    raw['source_notes'] ?? raw['sourceNotes'] ?? raw['notes'] ?? raw['call_notes'] ?? raw['callNotes'] ?? ''
  );

  const engineRaw = raw['engine'];
  const engine =
    engineRaw === 'deterministic' || engineRaw === 'groq' ? engineRaw : undefined;

  return {
    id: String(raw['id'] ?? `prop-${Date.now()}`),
    reference: String(
      raw['reference'] ?? `CL-${String(raw['id'] ?? '001').slice(0, 6).toUpperCase()}`
    ),
    title: String(raw['title'] ?? 'Proposition Commerciale'),
    client_name: String(raw['client_name'] ?? raw['clientName'] ?? 'Client'),
    client_company: String(raw['client_company'] ?? raw['clientCompany'] ?? 'Entreprise'),
    client_email: String(raw['client_email'] ?? raw['clientEmail'] ?? ''),
    agency_name: String(raw['agency_name'] ?? raw['agencyName'] ?? 'CloseAI Studio'),
    currency,
    status,
    backend_status: backendStatus,
    executive_summary: String(raw['executive_summary'] ?? raw['executiveSummary'] ?? ''),
    pain_points: asStringArray(raw['pain_points'] ?? raw['painPoints']),
    deliverables: asStringArray(raw['deliverables']),
    line_items: lineItems,
    milestones,
    subtotal,
    tax_rate: taxRate,
    tax,
    total,
    total_amount: total,
    deposit_percent: depositPercent,
    deposit_percentage: depositPercent,
    deposit_amount: depositAmount,
    deposit_paid: depositPaid || status === 'paid',
    deposit_paid_at: depositPaidAt,
    validity_days: validityDays,
    expires_at: expiresAt,
    timeline_weeks: timelineWeeks,
    valid_until: validUntil,
    sent_at: asNullableString(raw['sent_at'] ?? raw['sentAt']),
    created_at: String(raw['created_at'] ?? raw['createdAt'] ?? new Date().toISOString()),
    updated_at: asNullableString(raw['updated_at'] ?? raw['updatedAt']),
    signed_by: signedBy,
    signed_by_name: signedByName,
    signed_role: asNullableString(raw['signed_role'] ?? raw['signedRole']),
    signed_at: asNullableString(raw['signed_at'] ?? raw['signedAt']),
    signature_image: String(raw['signature_image'] ?? raw['signatureImage'] ?? ''),
    signature_hash: String(raw['signature_hash'] ?? raw['signatureHash'] ?? ''),
    signed_ip: asNullableString(raw['signed_ip'] ?? raw['signedIp']),
    view_count: viewCount,
    last_viewed_at: asNullableString(raw['last_viewed_at'] ?? raw['lastViewedAt']),
    version: asFiniteNumber(raw['version'], 1),
    source_notes: sourceNotes,
    call_notes: sourceNotes,
    public_token: asNullableString(raw['public_token'] ?? raw['publicToken']),
    events_count: asFiniteNumber(raw['events_count'] ?? raw['eventsCount'], 0),
    ...(engine ? { engine } : {}),
  };
}

export function formatCurrency(amount: number, currency: Currency): string {
  const safeAmount = Number.isFinite(amount) ? amount : 0;
  if (currency === 'XAF' || currency === 'XOF') {
    return `${Math.round(safeAmount).toLocaleString('fr-FR')} FCFA`;
  }
  const locale = currency === 'EUR' ? 'fr-FR' : 'en-US';
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency,
    maximumFractionDigits: 0,
  }).format(safeAmount);
}

export function getStatusLabel(status: DealStatus, locale: Locale): string {
  const labels: Record<Locale, Record<DealStatus, string>> = {
    fr: {
      draft: 'Brouillon',
      sent: 'Envoyé',
      viewed: 'Consulté',
      signed: 'Signé',
      paid: 'Acompte payé',
    },
    en: {
      draft: 'Draft',
      sent: 'Sent',
      viewed: 'Viewed',
      signed: 'Signed',
      paid: 'Deposit Paid',
    },
  };
  return labels[locale][status];
}
