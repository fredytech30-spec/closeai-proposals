import assert from 'node:assert/strict';
import test from 'node:test';
import type { Proposal } from '../../models/proposal.model';
import {
  DEFAULT_UI_STATE,
  buildAppUrl,
  buildClientShareUrl,
  findProposalByIdentifier,
  parseDeepLinkSearch,
  parsePersistedUiState,
  resolveInitialUiState,
  serializePersistedUiState,
} from './url-state.ts';

function createMinimalProposal(id: string, reference: string): Proposal {
  return {
    id,
    reference,
    title: 'Proposal',
    client_name: 'Claire',
    client_company: 'KronoPay',
    client_email: 'claire@kronopay.io',
    agency_name: 'CloseAI Studio',
    currency: 'EUR',
    status: 'sent',
    backend_status: 'SENT',
    executive_summary: '',
    pain_points: [],
    deliverables: [],
    line_items: [],
    milestones: [],
    subtotal: 1000,
    tax_rate: 0,
    tax: 0,
    total: 1000,
    total_amount: 1000,
    deposit_percent: 30,
    deposit_percentage: 30,
    deposit_amount: 300,
    deposit_paid: false,
    deposit_paid_at: null,
    validity_days: 14,
    expires_at: null,
    timeline_weeks: 4,
    valid_until: '2027-01-31',
    sent_at: null,
    created_at: '2026-12-30T10:00:00Z',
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
    public_token: null,
    events_count: 0,
  };
}

test('parseDeepLinkSearch extracts proposal id, client/agency mode, view, and locale', () => {
  const clientDeepLink = parseDeepLinkSearch('?proposal=abc-123&mode=client&locale=en');
  assert.deepEqual(clientDeepLink, {
    hasDeepLink: true,
    activeView: 'portal',
    proposalId: 'abc-123',
    portalMode: 'client',
    locale: 'en',
  });

  const defaultModeWhenProposalPresent = parseDeepLinkSearch('?proposal=CL-2026-101');
  assert.equal(defaultModeWhenProposalPresent.activeView, 'portal');
  assert.equal(defaultModeWhenProposalPresent.proposalId, 'CL-2026-101');
  assert.equal(defaultModeWhenProposalPresent.portalMode, 'client');

  const studioLink = parseDeepLinkSearch('?view=studio&lang=fr');
  assert.deepEqual(studioLink, {
    hasDeepLink: true,
    activeView: 'studio',
    proposalId: null,
    portalMode: null,
    locale: 'fr',
  });

  // Portal view without proposal id safely falls back to pipeline
  const orphanPortal = parseDeepLinkSearch('?view=portal&mode=invalid');
  assert.equal(orphanPortal.activeView, 'pipeline');
  assert.equal(orphanPortal.portalMode, null);
});

test('parsePersistedUiState validates JSON safely and rejects malformed data', () => {
  assert.equal(parsePersistedUiState(null), null);
  assert.equal(parsePersistedUiState('not-json'), null);
  assert.equal(parsePersistedUiState('[1, 2, 3]'), null);

  const valid = serializePersistedUiState({
    activeView: 'portal',
    selectedProposalId: 'prop-9',
    portalMode: 'agency',
    locale: 'en',
  });
  assert.deepEqual(parsePersistedUiState(valid), {
    activeView: 'portal',
    selectedProposalId: 'prop-9',
    portalMode: 'agency',
    locale: 'en',
  });

  const partial = parsePersistedUiState('{"activeView":"bogus","locale":"en","selectedProposalId":"  "}');
  assert.deepEqual(partial, {
    locale: 'en',
    selectedProposalId: null,
  });
});

test('resolveInitialUiState prioritizes URL deep-link over persisted state and guards orphan portal', () => {
  const fromUrl = resolveInitialUiState('?proposal=uuid-42&mode=client', {
    activeView: 'studio',
    selectedProposalId: 'old-id',
    portalMode: 'agency',
    locale: 'en',
  });
  assert.equal(fromUrl.fromUrlDeepLink, true);
  assert.deepEqual(fromUrl.state, {
    activeView: 'portal',
    selectedProposalId: 'uuid-42',
    portalMode: 'client',
    locale: 'en',
  });

  const fromStorage = resolveInitialUiState('', {
    activeView: 'portal',
    selectedProposalId: 'saved-7',
    portalMode: 'agency',
    locale: 'en',
  });
  assert.equal(fromStorage.fromUrlDeepLink, false);
  assert.deepEqual(fromStorage.state, {
    activeView: 'portal',
    selectedProposalId: 'saved-7',
    portalMode: 'agency',
    locale: 'en',
  });

  const orphanStorage = resolveInitialUiState('', {
    activeView: 'portal',
    selectedProposalId: null,
  });
  assert.deepEqual(orphanStorage.state, DEFAULT_UI_STATE);
});

test('buildAppUrl and buildClientShareUrl produce clean, canonical URLs', () => {
  assert.equal(
    buildAppUrl('http://localhost:4200/?view=studio&utm=1', {
      activeView: 'portal',
      selectedProposalId: 'prop-1',
      portalMode: 'client',
      locale: 'fr',
    }),
    '/?utm=1&proposal=prop-1&mode=client'
  );

  assert.equal(
    buildAppUrl('http://localhost:4200/?proposal=prop-1&mode=client', {
      activeView: 'pipeline',
      selectedProposalId: null,
      portalMode: 'client',
      locale: 'fr',
    }),
    '/'
  );

  assert.equal(
    buildAppUrl('http://localhost:4200/', {
      activeView: 'studio',
      selectedProposalId: null,
      portalMode: 'client',
      locale: 'fr',
    }),
    '/?view=studio'
  );

  assert.equal(
    buildClientShareUrl('https://closeai.app/', '/', 'id with space'),
    'https://closeai.app/?proposal=id+with+space&mode=client'
  );
});

test('findProposalByIdentifier matches UUID id or case-insensitive reference', () => {
  const p1 = createMinimalProposal('uuid-1', 'CL-2026-101');
  const p2 = createMinimalProposal('uuid-2', 'CL-2026-202');

  assert.equal(findProposalByIdentifier([p1, p2], 'uuid-2')?.id, 'uuid-2');
  assert.equal(findProposalByIdentifier([p1, p2], 'cl-2026-101')?.id, 'uuid-1');
  assert.equal(findProposalByIdentifier([p1, p2], 'missing'), null);
  assert.equal(findProposalByIdentifier([p1, p2], null), null);
});
