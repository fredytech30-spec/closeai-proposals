import type { DealStatus, Proposal } from '../../models/proposal.model';

export type FilterStatus = 'all' | DealStatus;
export type FilterCurrency = 'all' | 'EUR' | 'USD' | 'XAF';
export type SortColumn = 'reference' | 'client' | 'status' | 'amount' | 'deposit' | 'created_at';
export type SortDirection = 'asc' | 'desc';

export interface SortCriterion {
  column: SortColumn;
  direction: SortDirection;
}

export interface PipelineFilterOptions {
  status: FilterStatus;
  currency: FilterCurrency;
  query: string;
}

export interface SortIndicator {
  active: boolean;
  direction: SortDirection | null;
  priority: number | null;
}

export const STATUS_RANK: Record<DealStatus, number> = {
  draft: 0,
  sent: 1,
  viewed: 2,
  signed: 3,
  paid: 4,
};

export const DEFAULT_SORT_CRITERIA: readonly SortCriterion[] = [
  { column: 'created_at', direction: 'desc' },
];

export const MAX_SORT_CRITERIA = 3;

export function toEurEquivalent(amount: number, currency: Proposal['currency']): number {
  const safeAmount = Number.isFinite(amount) ? amount : 0;
  if (currency === 'USD') {
    return Math.round(safeAmount * 0.92);
  }
  if (currency === 'XOF' || currency === 'XAF') {
    return Math.round(safeAmount / 655.957);
  }
  return safeAmount;
}

export function matchesCurrencyFilter(
  currency: Proposal['currency'],
  filter: FilterCurrency
): boolean {
  if (filter === 'all') {
    return true;
  }
  if (filter === 'XAF') {
    return currency === 'XAF' || currency === 'XOF';
  }
  return currency === filter;
}

export function matchesSearchQuery(proposal: Proposal, rawQuery: string): boolean {
  const normalized = rawQuery.trim().toLowerCase();
  if (!normalized) {
    return true;
  }

  const tokens = normalized.split(/\s+/).filter(Boolean);
  if (tokens.length === 0) {
    return true;
  }

  const haystack = [
    proposal.reference,
    proposal.title,
    proposal.client_name,
    proposal.client_company,
    proposal.client_email,
  ]
    .join(' ')
    .toLowerCase();

  return tokens.every((token) => haystack.includes(token));
}

export function filterProposals(
  proposals: readonly Proposal[],
  options: PipelineFilterOptions
): Proposal[] {
  return proposals.filter((proposal) => {
    if (options.status !== 'all' && proposal.status !== options.status) {
      return false;
    }
    if (!matchesCurrencyFilter(proposal.currency, options.currency)) {
      return false;
    }
    return matchesSearchQuery(proposal, options.query);
  });
}

export function countProposalsByStatus(
  proposals: readonly Proposal[],
  currency: FilterCurrency,
  query: string
): Record<FilterStatus, number> {
  const counts: Record<FilterStatus, number> = {
    all: 0,
    draft: 0,
    sent: 0,
    viewed: 0,
    signed: 0,
    paid: 0,
  };

  for (const proposal of proposals) {
    if (!matchesCurrencyFilter(proposal.currency, currency)) {
      continue;
    }
    if (!matchesSearchQuery(proposal, query)) {
      continue;
    }
    counts.all += 1;
    counts[proposal.status] += 1;
  }

  return counts;
}

export function defaultDirectionForColumn(column: SortColumn): SortDirection {
  return column === 'reference' || column === 'client' ? 'asc' : 'desc';
}

export function toggleSortCriterion(
  current: readonly SortCriterion[],
  column: SortColumn,
  multiColumn: boolean
): SortCriterion[] {
  const active = current.length > 0 ? [...current] : [...DEFAULT_SORT_CRITERIA];
  const existingIndex = active.findIndex((criterion) => criterion.column === column);

  if (multiColumn) {
    if (existingIndex >= 0) {
      const existing = active[existingIndex];
      const flipped: SortDirection = existing.direction === 'asc' ? 'desc' : 'asc';
      return active.map((item, idx) =>
        idx === existingIndex ? { column: item.column, direction: flipped } : item
      );
    }
    const next: SortCriterion = {
      column,
      direction: defaultDirectionForColumn(column),
    };
    return [...active, next].slice(0, MAX_SORT_CRITERIA);
  }

  if (existingIndex === 0) {
    const flipped: SortDirection = active[0].direction === 'asc' ? 'desc' : 'asc';
    return [{ column, direction: flipped }, ...active.slice(1)];
  }

  const primary: SortCriterion = {
    column,
    direction: defaultDirectionForColumn(column),
  };
  const secondary = active.filter((item) => item.column !== column).slice(0, MAX_SORT_CRITERIA - 1);
  return [primary, ...secondary];
}

function parseTimestamp(iso: string | null | undefined): number {
  if (!iso) {
    return 0;
  }
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? ms : 0;
}

export function compareProposalsByColumn(
  a: Proposal,
  b: Proposal,
  column: SortColumn
): number {
  switch (column) {
    case 'reference': {
      const refCmp = a.reference.localeCompare(b.reference, undefined, {
        numeric: true,
        sensitivity: 'base',
      });
      if (refCmp !== 0) {
        return refCmp;
      }
      return a.title.localeCompare(b.title, undefined, { sensitivity: 'base' });
    }
    case 'client': {
      const companyCmp = a.client_company.localeCompare(b.client_company, undefined, {
        sensitivity: 'base',
      });
      if (companyCmp !== 0) {
        return companyCmp;
      }
      return a.client_name.localeCompare(b.client_name, undefined, { sensitivity: 'base' });
    }
    case 'status':
      return STATUS_RANK[a.status] - STATUS_RANK[b.status];
    case 'amount': {
      const eurDiff =
        toEurEquivalent(a.total_amount, a.currency) - toEurEquivalent(b.total_amount, b.currency);
      if (eurDiff !== 0) {
        return eurDiff;
      }
      return a.total_amount - b.total_amount;
    }
    case 'deposit': {
      const paidDiff = Number(a.deposit_paid) - Number(b.deposit_paid);
      if (paidDiff !== 0) {
        return paidDiff;
      }
      return (
        toEurEquivalent(a.deposit_amount, a.currency) -
        toEurEquivalent(b.deposit_amount, b.currency)
      );
    }
    case 'created_at':
    default:
      return parseTimestamp(a.created_at) - parseTimestamp(b.created_at);
  }
}

export function sortProposals(
  proposals: readonly Proposal[],
  criteria: readonly SortCriterion[]
): Proposal[] {
  const effectiveCriteria = criteria.length > 0 ? criteria : DEFAULT_SORT_CRITERIA;
  return [...proposals].sort((a, b) => {
    for (const criterion of effectiveCriteria) {
      const cmp = compareProposalsByColumn(a, b, criterion.column);
      if (cmp !== 0) {
        return criterion.direction === 'asc' ? cmp : -cmp;
      }
    }

    const fallbackTime = parseTimestamp(b.created_at) - parseTimestamp(a.created_at);
    if (fallbackTime !== 0) {
      return fallbackTime;
    }
    return a.reference.localeCompare(b.reference, undefined, {
      numeric: true,
      sensitivity: 'base',
    });
  });
}

export function getSortIndicator(
  criteria: readonly SortCriterion[],
  column: SortColumn
): SortIndicator {
  const index = criteria.findIndex((criterion) => criterion.column === column);
  if (index < 0) {
    return { active: false, direction: null, priority: null };
  }
  return {
    active: true,
    direction: criteria[index].direction,
    priority: criteria.length > 1 ? index + 1 : null,
  };
}
