import assert from 'node:assert/strict';
import test from 'node:test';
import type { Proposal } from '../../models/proposal.model';
import {
  DEFAULT_SORT_CRITERIA,
  MAX_SORT_CRITERIA,
  countProposalsByStatus,
  filterProposals,
  getSortIndicator,
  matchesSearchQuery,
  sortProposals,
  toEurEquivalent,
  toggleSortCriterion,
} from './pipeline-board.utils.ts';

function makeProposal(overrides: Partial<Proposal>): Proposal {
  return {
    id: 'prop-1',
    reference: 'CL-2027-001',
    title: 'Refonte SaaS B2B',
    client_name: 'Claire Delacroix',
    client_company: 'KronoPay SAS',
    client_email: 'claire@kronopay.io',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'draft',
    backend_status: 'DRAFT',
    executive_summary: '',
    pain_points: [],
    deliverables: [],
    line_items: [],
    milestones: [],
    subtotal: 10000,
    tax_rate: 0,
    tax: 0,
    total: 10000,
    total_amount: 10000,
    deposit_percent: 30,
    deposit_percentage: 30,
    deposit_amount: 3000,
    deposit_paid: false,
    deposit_paid_at: null,
    validity_days: 14,
    expires_at: null,
    timeline_weeks: 6,
    valid_until: '2027-02-01',
    sent_at: null,
    created_at: '2027-01-01T10:00:00Z',
    updated_at: null,
    signed_by: null,
    signed_by_name: '',
    signed_role: null,
    signed_at: null,
    signature_image: '',
    signature_hash: '',
    signed_ip: null,
    view_count: 0,
    last_viewed_at: null,
    version: 1,
    source_notes: '',
    call_notes: '',
    public_token: 'tok-1',
    events_count: 1,
    ...overrides,
  };
}

const SAMPLE_LIST: Proposal[] = [
  makeProposal({
    id: 'p1',
    reference: 'CL-2027-001',
    title: 'Refonte SaaS Onboarding',
    client_name: 'Claire Delacroix',
    client_company: 'KronoPay SAS',
    client_email: 'claire@kronopay.io',
    currency: 'EUR',
    status: 'sent',
    backend_status: 'SENT',
    total_amount: 30000,
    total: 30000,
    deposit_amount: 9000,
    deposit_paid: false,
    created_at: '2027-01-01T09:00:00Z',
  }),
  makeProposal({
    id: 'p2',
    reference: 'CL-2027-002',
    title: 'AI Support Copilot',
    client_name: 'Marcus Vance',
    client_company: 'Helios Logistics',
    client_email: 'mvance@helios.com',
    currency: 'USD',
    status: 'signed',
    backend_status: 'SIGNED',
    total_amount: 40000,
    total: 40000,
    deposit_amount: 12000,
    deposit_paid: false,
    created_at: '2027-01-01T11:00:00Z',
  }),
  makeProposal({
    id: 'p3',
    reference: 'CL-2027-003',
    title: 'Portail Distributeurs Mobile Money',
    client_name: 'Aminata Diallo',
    client_company: 'Teranga Distribution',
    client_email: 'a.diallo@terangadist.sn',
    currency: 'XOF',
    status: 'paid',
    backend_status: 'DEPOSIT_PAID',
    total_amount: 13119140,
    total: 13119140,
    deposit_amount: 3935742,
    deposit_paid: true,
    created_at: '2027-01-01T12:00:00Z',
  }),
  makeProposal({
    id: 'p4',
    reference: 'CL-2027-004',
    title: 'Audit Sécurité API',
    client_name: 'Claire Bernard',
    client_company: 'Helix Cloud',
    client_email: 'c.bernard@helix.eu',
    currency: 'EUR',
    status: 'draft',
    backend_status: 'DRAFT',
    total_amount: 12000,
    total: 12000,
    deposit_amount: 3600,
    deposit_paid: false,
    created_at: '2027-01-01T08:00:00Z',
  }),
];

test('matchesSearchQuery performs case-insensitive multi-token matching across proposal fields', () => {
  const target = SAMPLE_LIST[0];
  assert.equal(matchesSearchQuery(target, ''), true);
  assert.equal(matchesSearchQuery(target, 'kronopay'), true);
  assert.equal(matchesSearchQuery(target, 'cl-2027-001 claire'), true);
  assert.equal(matchesSearchQuery(target, 'claire@kronopay.io'), true);
  assert.equal(matchesSearchQuery(target, 'kronopay helios'), false);
});

test('filterProposals and countProposalsByStatus filter by status, normalized FCFA currency, and query', () => {
  const xafMatches = filterProposals(SAMPLE_LIST, {
    status: 'all',
    currency: 'XAF',
    query: '',
  });
  assert.deepEqual(
    xafMatches.map((p) => p.id),
    ['p3']
  );

  const claireDrafts = filterProposals(SAMPLE_LIST, {
    status: 'draft',
    currency: 'EUR',
    query: 'claire',
  });
  assert.deepEqual(
    claireDrafts.map((p) => p.id),
    ['p4']
  );

  const counts = countProposalsByStatus(SAMPLE_LIST, 'EUR', 'claire');
  assert.deepEqual(counts, {
    all: 2,
    draft: 1,
    sent: 1,
    viewed: 0,
    signed: 0,
    paid: 0,
  });
});

test('toggleSortCriterion supports primary flipping and Shift+Click multi-column stack up to MAX_SORT_CRITERIA', () => {
  assert.equal(MAX_SORT_CRITERIA, 3);

  const step1 = toggleSortCriterion(DEFAULT_SORT_CRITERIA, 'amount', false);
  assert.deepEqual(step1, [
    { column: 'amount', direction: 'desc' },
    { column: 'created_at', direction: 'desc' },
  ]);

  const step2 = toggleSortCriterion(step1, 'amount', false);
  assert.deepEqual(step2, [
    { column: 'amount', direction: 'asc' },
    { column: 'created_at', direction: 'desc' },
  ]);

  const step3 = toggleSortCriterion(step2, 'client', true);
  assert.deepEqual(step3, [
    { column: 'amount', direction: 'asc' },
    { column: 'created_at', direction: 'desc' },
    { column: 'client', direction: 'asc' },
  ]);

  // Flipping existing secondary column in multi-column mode updates direction in place
  const step4 = toggleSortCriterion(step3, 'client', true);
  assert.deepEqual(step4, [
    { column: 'amount', direction: 'asc' },
    { column: 'created_at', direction: 'desc' },
    { column: 'client', direction: 'desc' },
  ]);

  assert.deepEqual(getSortIndicator(step4, 'amount'), {
    active: true,
    direction: 'asc',
    priority: 1,
  });
  assert.deepEqual(getSortIndicator(step4, 'client'), {
    active: true,
    direction: 'desc',
    priority: 3,
  });
  assert.deepEqual(getSortIndicator(step4, 'status'), {
    active: false,
    direction: null,
    priority: null,
  });
});

test('sortProposals orders deterministically across single and multi-column criteria with EUR normalization', () => {
  assert.equal(toEurEquivalent(40000, 'USD'), 36800);
  assert.equal(toEurEquivalent(13119140, 'XOF'), 20000);

  const byEurAmountDesc = sortProposals(SAMPLE_LIST, [{ column: 'amount', direction: 'desc' }]);
  assert.deepEqual(
    byEurAmountDesc.map((p) => p.id),
    ['p2', 'p1', 'p3', 'p4']
  );

  // Equal EUR amounts tie-broken by secondary criterion (client asc)
  const tiedA = makeProposal({
    id: 't1',
    reference: 'CL-2027-010',
    client_company: 'Zenith',
    total_amount: 15000,
    created_at: '2027-01-01T10:00:00Z',
  });
  const tiedB = makeProposal({
    id: 't2',
    reference: 'CL-2027-011',
    client_company: 'Alpha',
    total_amount: 15000,
    created_at: '2027-01-01T11:00:00Z',
  });
  const multiSorted = sortProposals(
    [tiedA, tiedB],
    [
      { column: 'amount', direction: 'desc' },
      { column: 'client', direction: 'asc' },
    ]
  );
  assert.deepEqual(
    multiSorted.map((p) => p.id),
    ['t2', 't1']
  );
});
