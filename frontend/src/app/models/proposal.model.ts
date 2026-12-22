export type DealStatus = 'draft' | 'sent' | 'viewed' | 'signed' | 'paid';

export type Currency = 'EUR' | 'USD' | 'XOF';

export type Locale = 'fr' | 'en';

export interface LineItem {
  id: string;
  title: string;
  description: string;
  days: number;
  daily_rate: number;
  total: number;
}

export interface Milestone {
  id: string;
  label: string;
  percentage: number;
  amount: number;
  due_trigger: string;
  paid: boolean;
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
  executive_summary: string;
  pain_points: string[];
  deliverables: string[];
  line_items: LineItem[];
  milestones: Milestone[];
  subtotal: number;
  tax_rate: number;
  total_amount: number;
  deposit_percentage: number;
  deposit_amount: number;
  deposit_paid: boolean;
  deposit_paid_at: string | null;
  timeline_weeks: number;
  valid_until: string;
  created_at: string;
  signed_by: string | null;
  signed_role: string | null;
  signed_at: string | null;
  call_notes: string;
}

export interface GenerateProposalPayload {
  client_name: string;
  client_company: string;
  client_email: string;
  currency: Currency;
  call_notes: string;
  language: Locale;
}

export interface SignProposalPayload {
  signed_by: string;
  signed_role: string;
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
    tag: 'XOF · 8 sem.',
    client_name: 'Aminata Diallo',
    client_company: 'Teranga Distribution',
    client_email: 'a.diallo@terangadist.sn',
    currency: 'XOF',
    call_notes:
      "Entretien avec Aminata (DG, Teranga Distribution, Dakar). Ils gèrent 450 points de vente via WhatsApp et fichiers Excel, ce qui génère 18% d'erreurs de facturation et des ruptures de stock. Besoin : portail B2B de prise de commande, intégration paiement Wave & Orange Money, et tableau de bord marge/stock pour la direction. Enveloppe estimée 14 500 000 FCFA, déploiement pilote en 8 semaines.",
  },
];

export function formatCurrency(amount: number, currency: Currency): string {
  const safeAmount = Number.isFinite(amount) ? amount : 0;
  if (currency === 'XOF') {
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
