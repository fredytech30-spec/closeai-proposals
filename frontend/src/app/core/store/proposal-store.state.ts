import type {
  BackendProposalStatus,
  DealStatus,
  LineItem,
  Milestone,
  PatchProposalPayload,
  Proposal,
  SignProposalPayload,
} from '../../models/proposal.model';

export type SaveState = 'idle' | 'saving' | 'saved' | 'error';

export const DEFAULT_PATCH_DEBOUNCE_MS = 600;
export const SAVED_INDICATOR_DURATION_MS = 2400;

function toBackendStatus(status: DealStatus): BackendProposalStatus {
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

export function mergePatchPayloads(
  base: PatchProposalPayload,
  incoming: PatchProposalPayload
): PatchProposalPayload {
  return {
    ...base,
    ...incoming,
    expected_version: base.expected_version ?? incoming.expected_version,
  };
}

export function applyOptimisticPatchToProposal(
  existing: Proposal,
  payload: PatchProposalPayload,
  nowIso: string = new Date().toISOString()
): Proposal {
  const nextLineItems: LineItem[] = payload.line_items
    ? payload.line_items.map((item, idx) => {
        const quantity = item.quantity ?? item.days ?? 1;
        const unitPrice = item.unit_price ?? item.daily_rate ?? 0;
        const lineTotal = Math.round(quantity * unitPrice * 100) / 100;
        return {
          id: existing.line_items[idx]?.id ?? `li-opt-${idx + 1}`,
          title: item.title,
          description: item.description ?? '',
          quantity,
          unit_price: unitPrice,
          line_total: lineTotal,
          days: quantity,
          daily_rate: unitPrice,
          total: lineTotal,
        };
      })
    : existing.line_items;

  const subtotal =
    Math.round(nextLineItems.reduce((sum, item) => sum + item.line_total, 0) * 100) / 100;
  const taxRate = payload.tax_rate ?? existing.tax_rate;
  const tax = Math.round(subtotal * taxRate) / 100;
  const total = Math.round((subtotal + tax) * 100) / 100;
  const depositPercent = payload.deposit_percent ?? existing.deposit_percent;
  const depositAmount = Math.round((total * depositPercent) / 100);

  const nextMilestones: Milestone[] = payload.milestones
    ? payload.milestones.map((ms, idx) => ({
        id: existing.milestones[idx]?.id ?? `ms-opt-${idx + 1}`,
        title: ms.title,
        due_offset: ms.due_offset ?? '',
        percentage: ms.percentage,
        amount: Math.round((total * ms.percentage) / 100),
        label: ms.title,
        due_trigger: ms.due_offset ?? '',
        paid: idx === 0 && existing.deposit_paid,
      }))
    : existing.milestones.map((ms) => ({
        ...ms,
        amount: Math.round((total * ms.percentage) / 100),
      }));

  const nextNotes = payload.notes ?? existing.source_notes;

  return {
    ...existing,
    title: payload.title ?? existing.title,
    client_name: payload.client_name ?? existing.client_name,
    client_company: payload.client_company ?? existing.client_company,
    client_email: payload.client_email ?? existing.client_email,
    currency: payload.currency ?? existing.currency,
    executive_summary: payload.executive_summary ?? existing.executive_summary,
    source_notes: nextNotes,
    call_notes: nextNotes,
    deliverables: payload.deliverables ?? existing.deliverables,
    tax_rate: taxRate,
    tax,
    subtotal,
    total,
    total_amount: total,
    deposit_percent: depositPercent,
    deposit_percentage: depositPercent,
    deposit_amount: depositAmount,
    validity_days: payload.validity_days ?? existing.validity_days,
    line_items: nextLineItems,
    milestones: nextMilestones,
    version: existing.version + 1,
    updated_at: nowIso,
  };
}

export function applyOptimisticStatusToProposal(
  existing: Proposal,
  status: DealStatus,
  nowIso: string = new Date().toISOString()
): Proposal {
  const isPaid = status === 'paid' || existing.deposit_paid;
  const nextMilestones = isPaid
    ? existing.milestones.map((m, idx) => (idx === 0 ? { ...m, paid: true } : m))
    : existing.milestones;

  return {
    ...existing,
    status,
    backend_status: toBackendStatus(status),
    sent_at: status === 'sent' && !existing.sent_at ? nowIso : existing.sent_at,
    view_count: status === 'viewed' ? Math.max(1, existing.view_count + 1) : existing.view_count,
    last_viewed_at: status === 'viewed' ? nowIso : existing.last_viewed_at,
    deposit_paid: isPaid,
    deposit_paid_at: isPaid ? (existing.deposit_paid_at ?? nowIso) : null,
    milestones: nextMilestones,
    version: existing.version + 1,
    updated_at: nowIso,
  };
}

export function applyOptimisticSignToProposal(
  existing: Proposal,
  payload: SignProposalPayload,
  nowIso: string = new Date().toISOString()
): Proposal {
  const signerName = (payload.signerName ?? payload.signed_by ?? '').trim();
  const nextStatus: DealStatus = existing.deposit_paid ? 'paid' : 'signed';

  return {
    ...existing,
    status: nextStatus,
    backend_status: toBackendStatus(nextStatus),
    signed_by: signerName || existing.signed_by,
    signed_by_name: signerName || existing.signed_by_name,
    signed_role: (payload.signed_role ?? '').trim() || existing.signed_role || 'Authorized Signatory',
    signed_at: nowIso,
    signature_image: payload.signatureImage ?? existing.signature_image,
    version: existing.version + 1,
    updated_at: nowIso,
  };
}

export function applyOptimisticPayDepositToProposal(
  existing: Proposal,
  nowIso: string = new Date().toISOString()
): Proposal {
  return {
    ...existing,
    status: 'paid',
    backend_status: 'DEPOSIT_PAID',
    deposit_paid: true,
    deposit_paid_at: nowIso,
    milestones: existing.milestones.map((m, idx) => (idx === 0 ? { ...m, paid: true } : m)),
    version: existing.version + 1,
    updated_at: nowIso,
  };
}

export function upsertProposalItem(
  list: readonly Proposal[],
  proposal: Proposal
): Proposal[] {
  const index = list.findIndex((item) => item.id === proposal.id);
  if (index >= 0) {
    return list.map((item) => (item.id === proposal.id ? proposal : item));
  }
  return [proposal, ...list];
}

export function removeProposalItem(
  list: readonly Proposal[],
  id: string
): { next: Proposal[]; removed: Proposal | null; index: number } {
  const index = list.findIndex((item) => item.id === id);
  if (index < 0) {
    return { next: [...list], removed: null, index: -1 };
  }
  const removed = list[index];
  const next = list.filter((item) => item.id !== id);
  return { next, removed, index };
}

export function rollbackProposalItem(
  list: readonly Proposal[],
  id: string,
  snapshot: Proposal | null,
  originalIndex: number = 0
): Proposal[] {
  if (!snapshot) {
    return list.filter((item) => item.id !== id);
  }
  const currentIndex = list.findIndex((item) => item.id === id);
  if (currentIndex >= 0) {
    return list.map((item) => (item.id === id ? snapshot : item));
  }
  const clampedIndex = Math.max(0, Math.min(originalIndex, list.length));
  return [...list.slice(0, clampedIndex), snapshot, ...list.slice(clampedIndex)];
}

export function resolveErrorMessage(err: unknown, fallback = 'Unexpected API error.'): string {
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}
