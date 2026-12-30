import assert from 'node:assert/strict';
import test from 'node:test';
import type { Proposal } from '../../models/proposal.model';
import {
  DEFAULT_PATCH_DEBOUNCE_MS,
  SAVED_INDICATOR_DURATION_MS,
  applyOptimisticPatchToProposal,
  applyOptimisticPayDepositToProposal,
  applyOptimisticSignToProposal,
  applyOptimisticStatusToProposal,
  mergePatchPayloads,
  removeProposalItem,
  resolveErrorMessage,
  rollbackProposalItem,
  upsertProposalItem,
} from './proposal-store.state.ts';

function createFixtureProposal(overrides?: Partial<Proposal>): Proposal {
  return {
    id: 'prop-1',
    reference: 'CL-2026-101',
    title: 'Initial Proposal',
    client_name: 'Claire Delacroix',
    client_company: 'KronoPay SAS',
    client_email: 'claire@kronopay.io',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'draft',
    backend_status: 'DRAFT',
    executive_summary: 'Summary',
    pain_points: ['Manual onboarding'],
    deliverables: ['Design System'],
    line_items: [
      {
        id: 'li-1',
        title: 'Discovery',
        description: 'Audit',
        quantity: 2,
        unit_price: 1000,
        line_total: 2000,
        days: 2,
        daily_rate: 1000,
        total: 2000,
      },
    ],
    milestones: [
      {
        id: 'ms-1',
        title: 'Deposit',
        due_offset: 'Signature',
        percentage: 30,
        amount: 600,
        label: 'Deposit',
        due_trigger: 'Signature',
        paid: false,
      },
      {
        id: 'ms-2',
        title: 'Beta',
        due_offset: 'Week 3',
        percentage: 40,
        amount: 800,
        label: 'Beta',
        due_trigger: 'Week 3',
        paid: false,
      },
      {
        id: 'ms-3',
        title: 'Final',
        due_offset: 'Go-live',
        percentage: 30,
        amount: 600,
        label: 'Final',
        due_trigger: 'Go-live',
        paid: false,
      },
    ],
    subtotal: 2000,
    tax_rate: 0,
    tax: 0,
    total: 2000,
    total_amount: 2000,
    deposit_percent: 30,
    deposit_percentage: 30,
    deposit_amount: 600,
    deposit_paid: false,
    deposit_paid_at: null,
    validity_days: 14,
    expires_at: null,
    timeline_weeks: 4,
    valid_until: '2027-01-31',
    sent_at: null,
    created_at: '2026-12-20T10:00:00Z',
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
    source_notes: 'Initial notes',
    call_notes: 'Initial notes',
    public_token: 'tok-1',
    events_count: 1,
    ...overrides,
  };
}

test('mergePatchPayloads preserves earliest expected_version and merges latest edits', () => {
  assert.equal(DEFAULT_PATCH_DEBOUNCE_MS, 600);
  assert.ok(SAVED_INDICATOR_DURATION_MS >= 1500);

  const merged = mergePatchPayloads(
    { expected_version: 3, title: 'Draft A', tax_rate: 10 },
    { expected_version: 4, title: 'Draft B', notes: 'Updated notes' }
  );

  assert.equal(merged.expected_version, 3);
  assert.equal(merged.title, 'Draft B');
  assert.equal(merged.tax_rate, 10);
  assert.equal(merged.notes, 'Updated notes');
});

test('applyOptimisticPatchToProposal recomputes totals, milestones, and version deterministically', () => {
  const initial = createFixtureProposal();
  const patched = applyOptimisticPatchToProposal(
    initial,
    {
      title: 'Refonte Portail',
      tax_rate: 20,
      line_items: [
        { title: 'Architecture', quantity: 5, unit_price: 1000 },
        { title: 'Implementation', quantity: 5, unit_price: 1000 },
      ],
    },
    '2026-12-30T16:00:00Z'
  );

  assert.equal(patched.title, 'Refonte Portail');
  assert.equal(patched.subtotal, 10000);
  assert.equal(patched.tax, 2000);
  assert.equal(patched.total, 12000);
  assert.equal(patched.deposit_amount, 3600);
  assert.deepEqual(
    patched.milestones.map((m) => m.amount),
    [3600, 4800, 3600]
  );
  assert.equal(patched.version, 2);
  assert.equal(patched.updated_at, '2026-12-30T16:00:00Z');
  assert.equal(initial.total, 2000);
  assert.equal(initial.version, 1);
});

test('optimistic lifecycle helpers update status, signature, and deposit immutably', () => {
  const draft = createFixtureProposal();
  const sent = applyOptimisticStatusToProposal(draft, 'sent', '2026-12-30T16:05:00Z');
  assert.equal(sent.status, 'sent');
  assert.equal(sent.backend_status, 'SENT');
  assert.equal(sent.sent_at, '2026-12-30T16:05:00Z');

  const signed = applyOptimisticSignToProposal(
    sent,
    { signerName: 'Claire Delacroix', signed_role: 'VP Product' },
    '2026-12-30T16:06:00Z'
  );
  assert.equal(signed.status, 'signed');
  assert.equal(signed.backend_status, 'SIGNED');
  assert.equal(signed.signed_by_name, 'Claire Delacroix');
  assert.equal(signed.signed_role, 'VP Product');

  const paid = applyOptimisticPayDepositToProposal(signed, '2026-12-30T16:07:00Z');
  assert.equal(paid.status, 'paid');
  assert.equal(paid.backend_status, 'DEPOSIT_PAID');
  assert.equal(paid.deposit_paid, true);
  assert.equal(paid.milestones[0]?.paid, true);
  assert.equal(paid.milestones[1]?.paid, false);
});

test('rollbackProposalItem restores pre-edit snapshot or deleted proposal at original index', () => {
  const p1 = createFixtureProposal({ id: 'p-1', title: 'One' });
  const p2 = createFixtureProposal({ id: 'p-2', title: 'Two' });
  const p3 = createFixtureProposal({ id: 'p-3', title: 'Three' });
  const list = [p1, p2, p3];

  // Optimistic edit then rollback on 409 conflict
  const edited = upsertProposalItem(list, { ...p2, title: 'Optimistic Two', version: 2 });
  assert.equal(edited[1]?.title, 'Optimistic Two');

  const rolledBackEdit = rollbackProposalItem(edited, 'p-2', p2, 1);
  assert.deepEqual(
    rolledBackEdit.map((p) => `${p.id}:${p.title}:${p.version}`),
    ['p-1:One:1', 'p-2:Two:1', 'p-3:Three:1']
  );

  // Optimistic delete then rollback restores exact position
  const removal = removeProposalItem(list, 'p-2');
  assert.deepEqual(
    removal.next.map((p) => p.id),
    ['p-1', 'p-3']
  );
  const rolledBackDelete = rollbackProposalItem(
    removal.next,
    'p-2',
    removal.removed,
    removal.index
  );
  assert.deepEqual(
    rolledBackDelete.map((p) => p.id),
    ['p-1', 'p-2', 'p-3']
  );

  // Null snapshot removes optimistically added item
  const withoutAdded = rollbackProposalItem([...list, createFixtureProposal({ id: 'p-4' })], 'p-4', null);
  assert.deepEqual(
    withoutAdded.map((p) => p.id),
    ['p-1', 'p-2', 'p-3']
  );
});

test('resolveErrorMessage extracts Error message or returns fallback', () => {
  assert.equal(resolveErrorMessage(new Error('Version conflict')), 'Version conflict');
  assert.equal(resolveErrorMessage(new Error('   '), 'Fallback msg'), 'Fallback msg');
  assert.equal(resolveErrorMessage('boom', 'Fallback msg'), 'Fallback msg');
});
