import type { Locale, Proposal } from '../../models/proposal.model';

export type ActiveView = 'pipeline' | 'studio' | 'portal';
export type PortalViewMode = 'agency' | 'client';

export const UI_STATE_STORAGE_KEY = 'closeai_angular_ui_state_v1';

export interface PersistedUiState {
  activeView: ActiveView;
  selectedProposalId: string | null;
  portalMode: PortalViewMode;
  locale: Locale;
}

export interface UrlDeepLinkParams {
  hasDeepLink: boolean;
  activeView: ActiveView | null;
  proposalId: string | null;
  portalMode: PortalViewMode | null;
  locale: Locale | null;
}

export const DEFAULT_UI_STATE: PersistedUiState = {
  activeView: 'pipeline',
  selectedProposalId: null,
  portalMode: 'client',
  locale: 'fr',
};

export function parseActiveView(raw: string | null | undefined): ActiveView | null {
  if (!raw) {
    return null;
  }
  const normalized = raw.trim().toLowerCase();
  if (normalized === 'pipeline' || normalized === 'studio' || normalized === 'portal') {
    return normalized;
  }
  return null;
}

export function parsePortalViewMode(raw: string | null | undefined): PortalViewMode | null {
  if (!raw) {
    return null;
  }
  const normalized = raw.trim().toLowerCase();
  if (normalized === 'agency' || normalized === 'client') {
    return normalized;
  }
  return null;
}

export function parseLocale(raw: string | null | undefined): Locale | null {
  if (!raw) {
    return null;
  }
  const normalized = raw.trim().toLowerCase();
  if (normalized === 'fr' || normalized === 'en') {
    return normalized;
  }
  return null;
}

export function parseDeepLinkSearch(search: string): UrlDeepLinkParams {
  const cleanSearch = search.startsWith('?') ? search.slice(1) : search;
  const params = new URLSearchParams(cleanSearch);

  const rawProposal = params.get('proposal');
  const proposalId = rawProposal && rawProposal.trim().length > 0 ? rawProposal.trim() : null;
  const parsedMode = parsePortalViewMode(params.get('mode'));
  const parsedView = parseActiveView(params.get('view'));
  const parsedLocale = parseLocale(params.get('locale') ?? params.get('lang'));

  if (proposalId) {
    return {
      hasDeepLink: true,
      activeView: 'portal',
      proposalId,
      portalMode: parsedMode ?? 'client',
      locale: parsedLocale,
    };
  }

  return {
    hasDeepLink: parsedView !== null || parsedLocale !== null,
    activeView: parsedView === 'portal' ? 'pipeline' : parsedView,
    proposalId: null,
    portalMode: parsedMode,
    locale: parsedLocale,
  };
}

export function parsePersistedUiState(rawJson: string | null): Partial<PersistedUiState> | null {
  if (!rawJson || !rawJson.trim()) {
    return null;
  }
  try {
    const parsed: unknown = JSON.parse(rawJson);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return null;
    }
    const rec = parsed as Record<string, unknown>;
    const activeView =
      typeof rec['activeView'] === 'string' ? parseActiveView(rec['activeView']) : null;
    const portalMode =
      typeof rec['portalMode'] === 'string' ? parsePortalViewMode(rec['portalMode']) : null;
    const locale = typeof rec['locale'] === 'string' ? parseLocale(rec['locale']) : null;
    const selectedProposalId =
      typeof rec['selectedProposalId'] === 'string' && rec['selectedProposalId'].trim().length > 0
        ? rec['selectedProposalId'].trim()
        : null;

    return {
      ...(activeView ? { activeView } : {}),
      ...(portalMode ? { portalMode } : {}),
      ...(locale ? { locale } : {}),
      selectedProposalId,
    };
  } catch {
    return null;
  }
}

export function serializePersistedUiState(state: PersistedUiState): string {
  const normalized: PersistedUiState = {
    activeView: state.activeView,
    selectedProposalId: state.selectedProposalId ? state.selectedProposalId.trim() || null : null,
    portalMode: state.portalMode,
    locale: state.locale,
  };
  return JSON.stringify(normalized);
}

export function resolveInitialUiState(
  search: string,
  persisted: Partial<PersistedUiState> | null
): { state: PersistedUiState; fromUrlDeepLink: boolean } {
  const urlParams = parseDeepLinkSearch(search);

  const locale: Locale = urlParams.locale ?? persisted?.locale ?? DEFAULT_UI_STATE.locale;
  const portalMode: PortalViewMode =
    urlParams.portalMode ?? persisted?.portalMode ?? DEFAULT_UI_STATE.portalMode;

  if (urlParams.proposalId) {
    return {
      state: {
        activeView: 'portal',
        selectedProposalId: urlParams.proposalId,
        portalMode,
        locale,
      },
      fromUrlDeepLink: true,
    };
  }

  let activeView: ActiveView =
    urlParams.activeView ?? persisted?.activeView ?? DEFAULT_UI_STATE.activeView;
  let selectedProposalId: string | null =
    urlParams.activeView !== null
      ? null
      : (persisted?.selectedProposalId ?? DEFAULT_UI_STATE.selectedProposalId);

  if (activeView === 'portal' && !selectedProposalId) {
    activeView = 'pipeline';
    selectedProposalId = null;
  }

  return {
    state: {
      activeView,
      selectedProposalId,
      portalMode,
      locale,
    },
    fromUrlDeepLink: false,
  };
}

export function buildAppUrl(currentHref: string, state: PersistedUiState): string {
  const url = new URL(currentHref, 'http://localhost');
  url.searchParams.delete('proposal');
  url.searchParams.delete('mode');
  url.searchParams.delete('view');

  if (state.activeView === 'portal' && state.selectedProposalId) {
    url.searchParams.set('proposal', state.selectedProposalId);
    url.searchParams.set('mode', state.portalMode);
  } else if (state.activeView === 'studio') {
    url.searchParams.set('view', 'studio');
  }

  const query = url.searchParams.toString();
  return `${url.pathname}${query ? `?${query}` : ''}${url.hash}`;
}

export function buildClientShareUrl(
  origin: string,
  pathname: string,
  proposalId: string
): string {
  const normalizedOrigin = origin.replace(/\/+$/, '');
  const normalizedPath = pathname && pathname.startsWith('/') ? pathname : '/';
  const params = new URLSearchParams({
    proposal: proposalId.trim(),
    mode: 'client',
  });
  return `${normalizedOrigin}${normalizedPath}?${params.toString()}`;
}

export function findProposalByIdentifier(
  proposals: readonly Proposal[],
  identifier: string | null | undefined
): Proposal | null {
  const trimmed = identifier?.trim();
  if (!trimmed) {
    return null;
  }
  const byId = proposals.find((item) => item.id === trimmed);
  if (byId) {
    return byId;
  }
  const lower = trimmed.toLowerCase();
  return proposals.find((item) => item.reference.toLowerCase() === lower) ?? null;
}
