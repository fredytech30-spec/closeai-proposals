import { Injectable, inject } from '@angular/core';
import {
  DealStatus,
  FollowUpRequest,
  FollowUpResponse,
  GenerateProposalPayload,
  PatchProposalPayload,
  Proposal,
  ProposalAnalyticsResponse,
  ProposalEventsResponse,
  ProposalFilters,
  SignProposalPayload,
} from '../models/proposal.model';
import { ProposalApiService } from '../core/api/proposal-api.service';
import { ProposalStore } from '../core/store/proposal.store';

@Injectable({ providedIn: 'root' })
export class ProposalService {
  private readonly api = inject(ProposalApiService);
  private readonly store = inject(ProposalStore);

  readonly proposals = this.store.proposals;
  readonly selectedId = this.store.selectedId;
  readonly selectedProposal = this.store.selectedProposal;
  readonly loading = this.store.loading;
  readonly saving = this.store.saving;
  readonly saveState = this.store.saveState;
  readonly lastSavedAt = this.store.lastSavedAt;
  readonly error = this.store.error;
  readonly backendConnected = this.store.backendConnected;

  selectProposal(id: string | null): void {
    this.store.selectProposal(id);
  }

  async loadProposal(id: string): Promise<Proposal | null> {
    return this.store.loadProposal(id);
  }

  async fetchProposals(filters?: ProposalFilters): Promise<void> {
    return this.store.fetchProposals(filters);
  }

  async generateProposal(payload: GenerateProposalPayload): Promise<Proposal> {
    return this.store.generateProposal(payload);
  }

  async patchProposal(id: string, payload: PatchProposalPayload): Promise<Proposal> {
    return this.store.patchProposal(id, payload);
  }

  queuePatch(
    id: string,
    payload: PatchProposalPayload,
    options?: { debounceMs?: number; notifyOnError?: boolean }
  ): Promise<Proposal> {
    return this.store.queuePatch(id, payload, options);
  }

  async flushPatch(id: string): Promise<Proposal | null> {
    return this.store.flushPatch(id);
  }

  async duplicateProposal(id: string): Promise<Proposal> {
    return this.store.duplicateProposal(id);
  }

  async deleteProposal(id: string): Promise<void> {
    return this.store.deleteProposal(id);
  }

  async signProposal(id: string, payload: SignProposalPayload): Promise<Proposal> {
    return this.store.signProposal(id, payload);
  }

  async payDeposit(id: string): Promise<Proposal> {
    return this.store.payDeposit(id);
  }

  async updateStatus(id: string, status: DealStatus): Promise<Proposal> {
    return this.store.updateStatus(id, status);
  }

  async getProposalEvents(id: string): Promise<ProposalEventsResponse> {
    return this.api.getProposalEvents(id);
  }

  async generateFollowUp(id: string, payload?: FollowUpRequest): Promise<FollowUpResponse> {
    return this.api.generateFollowUp(id, payload);
  }

  async getAnalytics(filters?: ProposalFilters): Promise<ProposalAnalyticsResponse> {
    return this.api.getAnalytics(filters);
  }

  async exportCsv(filters?: ProposalFilters): Promise<Blob> {
    return this.api.exportCsv(filters);
  }
}
