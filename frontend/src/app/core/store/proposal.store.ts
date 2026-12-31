import { Injectable, OnDestroy, computed, inject, signal } from '@angular/core';
import {
  DealStatus,
  GenerateProposalPayload,
  PatchProposalPayload,
  Proposal,
  ProposalFilters,
  SignProposalPayload,
  asRecord,
  normalizeProposal,
} from '../../models/proposal.model';
import { ApiClientError, ProposalApiService } from '../api/proposal-api.service';
import { findProposalByIdentifier } from '../navigation/url-state';
import { ToastStore } from './toast.store';
import {
  SEED_PROPOSALS,
  buildLocalDuplicateProposal,
  buildLocalProposalFromPayload,
} from './proposal-seed.data';
import {
  DEFAULT_PATCH_DEBOUNCE_MS,
  SAVED_INDICATOR_DURATION_MS,
  SaveState,
  applyOptimisticPatchToProposal,
  applyOptimisticPayDepositToProposal,
  applyOptimisticSignToProposal,
  applyOptimisticStatusToProposal,
  mergePatchPayloads,
  removeProposalItem,
  resolveErrorMessage,
  rollbackProposalItem,
  upsertProposalItem,
} from './proposal-store.state';

export * from './proposal-store.state';

const STORAGE_KEY = 'closeai_angular_proposals_v1';

interface PatchWaiter {
  resolve: (proposal: Proposal) => void;
  reject: (err: unknown) => void;
}

interface PendingPatchBatch {
  snapshot: Proposal;
  snapshotIndex: number;
  mergedPayload: PatchProposalPayload;
  timer: ReturnType<typeof setTimeout> | null;
  waiters: PatchWaiter[];
  notifyOnError: boolean;
}

@Injectable({ providedIn: 'root' })
export class ProposalStore implements OnDestroy {
  private readonly api = inject(ProposalApiService);
  private readonly toastStore = inject(ToastStore);

  private readonly _proposals = signal<Proposal[]>(this.loadLocalProposals());
  private readonly _selectedId = signal<string | null>(null);
  private readonly _loading = signal<boolean>(false);
  private readonly _saving = signal<boolean>(false);
  private readonly _saveState = signal<SaveState>('idle');
  private readonly _lastSavedAt = signal<string | null>(null);
  private readonly _error = signal<string | null>(null);
  private readonly _backendConnected = signal<boolean>(false);
  private readonly _filters = signal<ProposalFilters>({});

  private activeSaveCount = 0;
  private savedResetTimer: ReturnType<typeof setTimeout> | null = null;
  private readonly patchQueues = new Map<string, PendingPatchBatch>();

  readonly proposals = this._proposals.asReadonly();
  readonly selectedId = this._selectedId.asReadonly();
  readonly selectedProposal = computed<Proposal | null>(() => {
    return findProposalByIdentifier(this._proposals(), this._selectedId());
  });
  readonly loading = this._loading.asReadonly();
  readonly saving = this._saving.asReadonly();
  readonly saveState = this._saveState.asReadonly();
  readonly isSaving = computed(() => this._saveState() === 'saving');
  readonly isSaved = computed(() => this._saveState() === 'saved');
  readonly lastSavedAt = this._lastSavedAt.asReadonly();
  readonly error = this._error.asReadonly();
  readonly backendConnected = this._backendConnected.asReadonly();
  readonly filters = this._filters.asReadonly();
  readonly count = computed(() => this._proposals().length);

  selectProposal(id: string | null): void {
    this._selectedId.set(id);
  }

  async loadProposal(id: string): Promise<Proposal | null> {
    const existing = findProposalByIdentifier(this._proposals(), id);
    if (existing) {
      this._selectedId.set(existing.id);
      return existing;
    }

    this._loading.set(true);
    this._error.set(null);

    try {
      const fetched = await this.api.getProposal(id);
      this._backendConnected.set(true);
      this.upsertLocalProposal(fetched);
      this._selectedId.set(fetched.id);
      return fetched;
    } catch (err) {
      if (this.shouldFallbackOffline(err)) {
        this._backendConnected.set(false);
      } else if (err instanceof ApiClientError && err.status !== 404) {
        this._error.set(resolveErrorMessage(err));
      }
      return null;
    } finally {
      this._loading.set(false);
    }
  }

  clearError(): void {
    this._error.set(null);
    if (this._saveState() === 'error') {
      this._saveState.set('idle');
    }
  }

  async fetchProposals(filters?: ProposalFilters): Promise<void> {
    this._loading.set(true);
    this._error.set(null);
    this._filters.set(filters ?? {});

    try {
      const response = await this.api.listProposals(filters);
      this._backendConnected.set(true);
      if (response.proposals.length > 0 || filters) {
        this._proposals.set(response.proposals);
        if (!filters) {
          this.saveLocalProposals(response.proposals);
        }
      }
    } catch (err) {
      if (this.shouldFallbackOffline(err)) {
        this._backendConnected.set(false);
        this._proposals.set(this.loadLocalProposals());
      } else {
        this._error.set(resolveErrorMessage(err));
      }
    } finally {
      this._loading.set(false);
    }
  }

  async generateProposal(payload: GenerateProposalPayload): Promise<Proposal> {
    this._loading.set(true);
    this._error.set(null);
    this.beginSaving();

    try {
      const created = await this.api.generateProposal(payload);
      this._backendConnected.set(true);
      this.upsertLocalProposal(created);
      this._selectedId.set(created.id);
      this.finishSavingSuccess();
      return created;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this._backendConnected.set(true);
        this._error.set(resolveErrorMessage(err));
        this.finishSavingError();
        throw err;
      }
      this._backendConnected.set(false);
      const generated = buildLocalProposalFromPayload(payload, this._proposals().length);
      this.upsertLocalProposal(generated);
      this._selectedId.set(generated.id);
      this.finishSavingSuccess();
      return generated;
    } finally {
      this._loading.set(false);
    }
  }

  queuePatch(
    id: string,
    payload: PatchProposalPayload,
    options?: { debounceMs?: number; notifyOnError?: boolean }
  ): Promise<Proposal> {
    const currentList = this._proposals();
    const index = currentList.findIndex((item) => item.id === id);
    if (index < 0) {
      return Promise.reject(new Error('Proposal not found'));
    }

    const existing = currentList[index];
    const optimistic = applyOptimisticPatchToProposal(existing, payload);
    this._error.set(null);
    this._proposals.update((list) => upsertProposalItem(list, optimistic));

    const existingBatch = this.patchQueues.get(id);
    const debounceMs = Math.max(0, options?.debounceMs ?? DEFAULT_PATCH_DEBOUNCE_MS);
    const notifyOnError = options?.notifyOnError ?? true;

    return new Promise<Proposal>((resolve, reject) => {
      if (existingBatch) {
        if (existingBatch.timer !== null) {
          clearTimeout(existingBatch.timer);
          existingBatch.timer = null;
        }
        existingBatch.mergedPayload = mergePatchPayloads(existingBatch.mergedPayload, payload);
        existingBatch.notifyOnError = existingBatch.notifyOnError && notifyOnError;
        existingBatch.waiters.push({ resolve, reject });
        existingBatch.timer = setTimeout(() => {
          void this.flushPatch(id);
        }, debounceMs);
        return;
      }

      this.beginSaving();
      const batch: PendingPatchBatch = {
        snapshot: existing,
        snapshotIndex: index,
        mergedPayload: {
          expected_version: payload.expected_version ?? existing.version,
          ...payload,
        },
        timer: null,
        waiters: [{ resolve, reject }],
        notifyOnError,
      };
      this.patchQueues.set(id, batch);

      batch.timer = setTimeout(() => {
        void this.flushPatch(id);
      }, debounceMs);
    });
  }

  async flushPatch(id: string): Promise<Proposal | null> {
    const batch = this.patchQueues.get(id);
    if (!batch) {
      return null;
    }

    if (batch.timer !== null) {
      clearTimeout(batch.timer);
      batch.timer = null;
    }
    this.patchQueues.delete(id);

    try {
      const updated = await this.api.patchProposal(id, batch.mergedPayload);
      this._backendConnected.set(true);

      if (!this.patchQueues.has(id)) {
        this.upsertLocalProposal(updated);
      }
      this.finishSavingSuccess();
      for (const waiter of batch.waiters) {
        waiter.resolve(updated);
      }
      return updated;
    } catch (err) {
      if (this.shouldFallbackOffline(err)) {
        this._backendConnected.set(false);
        const current = this._proposals().find((item) => item.id === id) ?? batch.snapshot;
        this.saveLocalProposals(this._proposals());
        this.finishSavingSuccess();
        for (const waiter of batch.waiters) {
          waiter.resolve(current);
        }
        return current;
      }

      this._backendConnected.set(true);
      const message = resolveErrorMessage(err);
      this._error.set(message);

      if (!this.patchQueues.has(id)) {
        this._proposals.update((list) =>
          rollbackProposalItem(list, id, batch.snapshot, batch.snapshotIndex)
        );
        this.saveLocalProposals(this._proposals());
      }
      this.finishSavingError();

      if (batch.notifyOnError) {
        this.toastStore.error(message);
      }
      for (const waiter of batch.waiters) {
        waiter.reject(err);
      }
      throw err;
    }
  }

  async patchProposal(id: string, payload: PatchProposalPayload): Promise<Proposal> {
    const pendingPromise = this.queuePatch(id, payload, {
      debounceMs: 0,
      notifyOnError: false,
    });
    await this.flushPatch(id).catch(() => null);
    return pendingPromise;
  }

  async duplicateProposal(id: string): Promise<Proposal> {
    this._loading.set(true);
    this._error.set(null);
    this.beginSaving();

    try {
      const duplicated = await this.api.duplicateProposal(id);
      this._backendConnected.set(true);
      this.upsertLocalProposal(duplicated);
      this.finishSavingSuccess();
      return duplicated;
    } catch (err) {
      if (!this.shouldFallbackOffline(err)) {
        this._backendConnected.set(true);
        this._error.set(resolveErrorMessage(err));
        this.finishSavingError();
        throw err;
      }
      this._backendConnected.set(false);
      const existing = this._proposals().find((p) => p.id === id);
      if (!existing) {
        this.finishSavingError();
        throw new Error('Proposal not found');
      }
      const duplicated = buildLocalDuplicateProposal(existing, this._proposals().length);
      this.upsertLocalProposal(duplicated);
      this.finishSavingSuccess();
      return duplicated;
    } finally {
      this._loading.set(false);
    }
  }

  async deleteProposal(id: string): Promise<void> {
    const removal = removeProposalItem(this._proposals(), id);
    if (!removal.removed) {
      throw new Error('Proposal not found');
    }

    const previousSelectedId = this._selectedId();
    this._error.set(null);
    this._proposals.set(removal.next);
    if (previousSelectedId === id) {
      this._selectedId.set(null);
    }
    this.beginSaving();

    try {
      await this.api.deleteProposal(id);
      this._backendConnected.set(true);
      this.saveLocalProposals(this._proposals());
      this.finishSavingSuccess();
    } catch (err) {
      if (this.shouldFallbackOffline(err)) {
        this._backendConnected.set(false);
        this.saveLocalProposals(this._proposals());
        this.finishSavingSuccess();
        return;
      }

      this._backendConnected.set(true);
      this._proposals.update((list) =>
        rollbackProposalItem(list, id, removal.removed, removal.index)
      );
      if (previousSelectedId === id) {
        this._selectedId.set(previousSelectedId);
      }
      this.saveLocalProposals(this._proposals());
      this._error.set(resolveErrorMessage(err));
      this.finishSavingError();
      throw err;
    }
  }

  async signProposal(id: string, payload: SignProposalPayload): Promise<Proposal> {
    return this.runOptimisticMutation({
      id,
      optimisticUpdate: (current) => applyOptimisticSignToProposal(current, payload),
      remoteCall: async () => {
        const updated = await this.api.signProposal(id, payload);
        return payload.signed_role
          ? { ...updated, signed_role: payload.signed_role }
          : updated;
      },
      offlineUpdate: (current) => applyOptimisticSignToProposal(current, payload),
    });
  }

  async payDeposit(id: string): Promise<Proposal> {
    return this.runOptimisticMutation({
      id,
      optimisticUpdate: (current) => applyOptimisticPayDepositToProposal(current),
      remoteCall: () => this.api.payDeposit(id),
      offlineUpdate: (current) => applyOptimisticPayDepositToProposal(current),
    });
  }

  async updateStatus(id: string, status: DealStatus): Promise<Proposal> {
    return this.runOptimisticMutation({
      id,
      optimisticUpdate: (current) => applyOptimisticStatusToProposal(current, status),
      remoteCall: async (current) => {
        if (status === 'sent') {
          return this.api.sendProposal(id);
        }
        if (status === 'viewed' && current.public_token) {
          const publicView = await this.api.getPublicProposal(current.public_token);
          return {
            ...current,
            ...publicView,
            source_notes: current.source_notes,
            call_notes: current.call_notes,
            public_token: current.public_token,
            status: 'viewed',
          };
        }
        if (status === 'paid') {
          return this.api.payDeposit(id);
        }
        throw new ApiClientError({
          message: `Unsupported status transition '${status}'.`,
          status: 0,
          code: 'local_only_transition',
          isNetworkError: true,
        });
      },
      offlineUpdate: (current) => applyOptimisticStatusToProposal(current, status),
    });
  }

  ngOnDestroy(): void {
    if (this.savedResetTimer !== null) {
      clearTimeout(this.savedResetTimer);
      this.savedResetTimer = null;
    }
    for (const batch of this.patchQueues.values()) {
      if (batch.timer !== null) {
        clearTimeout(batch.timer);
      }
    }
    this.patchQueues.clear();
  }

  private async runOptimisticMutation(options: {
    id: string;
    optimisticUpdate: (current: Proposal) => Proposal;
    remoteCall: (current: Proposal) => Promise<Proposal>;
    offlineUpdate: (current: Proposal) => Proposal;
  }): Promise<Proposal> {
    const currentList = this._proposals();
    const snapshotIndex = currentList.findIndex((item) => item.id === options.id);
    if (snapshotIndex < 0) {
      throw new Error('Proposal not found');
    }

    const snapshot = currentList[snapshotIndex];
    const optimistic = options.optimisticUpdate(snapshot);

    this._error.set(null);
    this._proposals.update((list) => upsertProposalItem(list, optimistic));
    this.beginSaving();

    try {
      const updated = await options.remoteCall(snapshot);
      this._backendConnected.set(true);
      this.upsertLocalProposal(updated);
      this.finishSavingSuccess();
      return updated;
    } catch (err) {
      if (this.shouldFallbackOffline(err)) {
        this._backendConnected.set(false);
        const localProposal = options.offlineUpdate(snapshot);
        this.upsertLocalProposal(localProposal);
        this.finishSavingSuccess();
        return localProposal;
      }

      this._backendConnected.set(true);
      this._proposals.update((list) =>
        rollbackProposalItem(list, options.id, snapshot, snapshotIndex)
      );
      this.saveLocalProposals(this._proposals());
      this._error.set(resolveErrorMessage(err));
      this.finishSavingError();
      throw err;
    }
  }

  private beginSaving(): void {
    this.activeSaveCount += 1;
    if (this.savedResetTimer !== null) {
      clearTimeout(this.savedResetTimer);
      this.savedResetTimer = null;
    }
    this._saving.set(true);
    this._saveState.set('saving');
  }

  private finishSavingSuccess(): void {
    this.activeSaveCount = Math.max(0, this.activeSaveCount - 1);
    this._lastSavedAt.set(new Date().toISOString());

    if (this.activeSaveCount > 0) {
      this._saving.set(true);
      this._saveState.set('saving');
      return;
    }

    this._saving.set(false);
    this._saveState.set('saved');
    this.savedResetTimer = setTimeout(() => {
      if (this.activeSaveCount === 0 && this._saveState() === 'saved') {
        this._saveState.set('idle');
      }
      this.savedResetTimer = null;
    }, SAVED_INDICATOR_DURATION_MS);
  }

  private finishSavingError(): void {
    this.activeSaveCount = Math.max(0, this.activeSaveCount - 1);
    if (this.activeSaveCount > 0) {
      this._saving.set(true);
      this._saveState.set('saving');
      return;
    }
    this._saving.set(false);
    this._saveState.set('error');
  }

  private shouldFallbackOffline(err: unknown): boolean {
    return !(err instanceof ApiClientError) || err.isNetworkError;
  }

  private upsertLocalProposal(proposal: Proposal): void {
    const next = upsertProposalItem(this._proposals(), proposal);
    this._proposals.set(next);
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
}
