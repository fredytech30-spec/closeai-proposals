import { Injectable, InjectionToken, inject } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import {
  ApiErrorEnvelope,
  FollowUpRequest,
  FollowUpResponse,
  GenerateProposalPayload,
  HealthResponse,
  PatchProposalPayload,
  Proposal,
  ProposalAnalyticsResponse,
  ProposalEventType,
  ProposalEventsResponse,
  ProposalFilters,
  ProposalListResponse,
  SignProposalPayload,
  asRecord,
  normalizeProposal,
  toApiCurrency,
} from '../../models/proposal.model';

export const CLOSEAI_API_BASE_URL = new InjectionToken<string>('CLOSEAI_API_BASE_URL', {
  providedIn: 'root',
  factory: () => 'http://localhost:8000/api',
});

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly isNetworkError: boolean;

  constructor(options: {
    message: string;
    status: number;
    code: string;
    details?: Record<string, unknown>;
    isNetworkError?: boolean;
  }) {
    super(options.message);
    this.name = 'ApiClientError';
    this.status = options.status;
    this.code = options.code;
    this.details = options.details ?? {};
    this.isNetworkError = Boolean(options.isNetworkError);
  }
}

@Injectable({ providedIn: 'root' })
export class ProposalApiService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = inject(CLOSEAI_API_BASE_URL).replace(/\/+$/, '');

  async checkHealth(): Promise<HealthResponse> {
    try {
      return await firstValueFrom(this.http.get<HealthResponse>(`${this.baseUrl}/health/`));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async listProposals(filters?: ProposalFilters): Promise<ProposalListResponse> {
    try {
      const params = this.buildFilterParams(filters);
      const raw = await firstValueFrom(
        this.http.get<unknown>(`${this.baseUrl}/proposals/`, { params })
      );
      const rec = asRecord(raw);
      const rawList = Array.isArray(raw)
        ? raw
        : Array.isArray(rec['proposals'])
          ? rec['proposals']
          : Array.isArray(rec['results'])
            ? rec['results']
            : [];
      const proposals = rawList.map((item) => normalizeProposal(asRecord(item)));
      const filtersObj = asRecord(rec['filters']);

      return {
        proposals,
        count: typeof rec['count'] === 'number' ? rec['count'] : proposals.length,
        filters: {
          status: typeof filtersObj['status'] === 'string' ? filtersObj['status'] : null,
          currency: typeof filtersObj['currency'] === 'string' ? filtersObj['currency'] : null,
          q: typeof filtersObj['q'] === 'string' ? filtersObj['q'] : null,
        },
      };
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async getProposal(id: string): Promise<Proposal> {
    try {
      const raw = await firstValueFrom(
        this.http.get<unknown>(`${this.baseUrl}/proposals/${encodeURIComponent(id)}/`)
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async generateProposal(payload: GenerateProposalPayload): Promise<Proposal> {
    try {
      const notes = (payload.notes || payload.call_notes || '').trim();
      const lang = payload.lang ?? payload.language ?? 'en';
      const body: Record<string, unknown> = {
        notes,
        client_name: payload.client_name.trim(),
        client_company: payload.client_company.trim(),
        client_email: payload.client_email.trim(),
        currency: toApiCurrency(payload.currency),
        lang,
      };
      if (payload.tax_rate !== undefined) {
        body['tax_rate'] = payload.tax_rate;
      }
      if (payload.deposit_percent !== undefined) {
        body['deposit_percent'] = payload.deposit_percent;
      }
      if (payload.validity_days !== undefined) {
        body['validity_days'] = payload.validity_days;
      }

      const raw = await firstValueFrom(
        this.http.post<unknown>(`${this.baseUrl}/proposals/generate/`, body)
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async patchProposal(id: string, payload: PatchProposalPayload): Promise<Proposal> {
    try {
      const body: Record<string, unknown> = {};
      if (payload.expected_version !== undefined) {
        body['expected_version'] = payload.expected_version;
      }
      if (payload.title !== undefined) {
        body['title'] = payload.title;
      }
      if (payload.client_name !== undefined) {
        body['client_name'] = payload.client_name;
      }
      if (payload.client_company !== undefined) {
        body['client_company'] = payload.client_company;
      }
      if (payload.client_email !== undefined) {
        body['client_email'] = payload.client_email;
      }
      if (payload.currency !== undefined) {
        body['currency'] = toApiCurrency(payload.currency);
      }
      if (payload.executive_summary !== undefined) {
        body['executive_summary'] = payload.executive_summary;
      }
      if (payload.notes !== undefined) {
        body['notes'] = payload.notes;
      }
      if (payload.deliverables !== undefined) {
        body['deliverables'] = payload.deliverables;
      }
      if (payload.tax_rate !== undefined) {
        body['tax_rate'] = payload.tax_rate;
      }
      if (payload.deposit_percent !== undefined) {
        body['deposit_percent'] = payload.deposit_percent;
      }
      if (payload.validity_days !== undefined) {
        body['validity_days'] = payload.validity_days;
      }
      if (payload.line_items !== undefined) {
        body['line_items'] = payload.line_items.map((item) => ({
          title: item.title,
          description: item.description ?? '',
          quantity: item.quantity ?? item.days ?? 1,
          unit_price: item.unit_price ?? item.daily_rate ?? 0,
        }));
      }
      if (payload.milestones !== undefined) {
        body['milestones'] = payload.milestones.map((ms) => ({
          title: ms.title,
          due_offset: ms.due_offset ?? '',
          percentage: ms.percentage,
        }));
      }

      const raw = await firstValueFrom(
        this.http.patch<unknown>(`${this.baseUrl}/proposals/${encodeURIComponent(id)}/`, body)
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async deleteProposal(id: string): Promise<{ deleted: boolean; id: string }> {
    try {
      return await firstValueFrom(
        this.http.delete<{ deleted: boolean; id: string }>(
          `${this.baseUrl}/proposals/${encodeURIComponent(id)}/`
        )
      );
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async duplicateProposal(id: string): Promise<Proposal> {
    try {
      const raw = await firstValueFrom(
        this.http.post<unknown>(
          `${this.baseUrl}/proposals/${encodeURIComponent(id)}/duplicate/`,
          {}
        )
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async sendProposal(id: string): Promise<Proposal> {
    try {
      const raw = await firstValueFrom(
        this.http.post<unknown>(`${this.baseUrl}/proposals/${encodeURIComponent(id)}/send/`, {})
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async signProposal(id: string, payload: SignProposalPayload): Promise<Proposal> {
    try {
      const body = this.buildSignRequestBody(payload);
      const raw = await firstValueFrom(
        this.http.post<unknown>(
          `${this.baseUrl}/proposals/${encodeURIComponent(id)}/sign/`,
          body
        )
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async payDeposit(id: string): Promise<Proposal> {
    try {
      const raw = await firstValueFrom(
        this.http.post<unknown>(
          `${this.baseUrl}/proposals/${encodeURIComponent(id)}/pay-deposit/`,
          {}
        )
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async getProposalEvents(
    id: string,
    options?: { event_type?: ProposalEventType; order?: 'asc' | 'desc'; limit?: number }
  ): Promise<ProposalEventsResponse> {
    try {
      let params = new HttpParams();
      if (options?.event_type) {
        params = params.set('event_type', options.event_type);
      }
      if (options?.order) {
        params = params.set('order', options.order);
      }
      if (options?.limit !== undefined) {
        params = params.set('limit', String(options.limit));
      }
      return await firstValueFrom(
        this.http.get<ProposalEventsResponse>(
          `${this.baseUrl}/proposals/${encodeURIComponent(id)}/events/`,
          { params }
        )
      );
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async generateFollowUp(id: string, payload?: FollowUpRequest): Promise<FollowUpResponse> {
    try {
      return await firstValueFrom(
        this.http.post<FollowUpResponse>(
          `${this.baseUrl}/proposals/${encodeURIComponent(id)}/follow-up/`,
          payload ?? {}
        )
      );
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async getAnalytics(filters?: ProposalFilters): Promise<ProposalAnalyticsResponse> {
    try {
      const params = this.buildFilterParams(filters);
      return await firstValueFrom(
        this.http.get<ProposalAnalyticsResponse>(`${this.baseUrl}/proposals/analytics/`, {
          params,
        })
      );
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async exportCsv(filters?: ProposalFilters): Promise<Blob> {
    try {
      const params = this.buildFilterParams(filters);
      return await firstValueFrom(
        this.http.get(`${this.baseUrl}/proposals/export.csv`, {
          params,
          responseType: 'blob',
        })
      );
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async getPublicProposal(token: string): Promise<Proposal> {
    try {
      const raw = await firstValueFrom(
        this.http.get<unknown>(
          `${this.baseUrl}/public/proposals/${encodeURIComponent(token)}/`
        )
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async signPublicProposal(token: string, payload: SignProposalPayload): Promise<Proposal> {
    try {
      const body = this.buildSignRequestBody(payload);
      const raw = await firstValueFrom(
        this.http.post<unknown>(
          `${this.baseUrl}/public/proposals/${encodeURIComponent(token)}/sign/`,
          body
        )
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  async payPublicProposalDeposit(token: string): Promise<Proposal> {
    try {
      const raw = await firstValueFrom(
        this.http.post<unknown>(
          `${this.baseUrl}/public/proposals/${encodeURIComponent(token)}/pay-deposit/`,
          {}
        )
      );
      return normalizeProposal(this.unwrapProposalObject(raw));
    } catch (error) {
      throw this.toApiClientError(error);
    }
  }

  private buildSignRequestBody(payload: SignProposalPayload): Record<string, unknown> {
    const signerName = (payload.signerName ?? payload.signed_by ?? '').trim();
    const body: Record<string, unknown> = {
      signerName,
    };
    if (payload.signatureImage) {
      body['signatureImage'] = payload.signatureImage;
    }
    return body;
  }

  private buildFilterParams(filters?: ProposalFilters): HttpParams {
    let params = new HttpParams();
    if (filters?.status) {
      params = params.set('status', filters.status);
    }
    if (filters?.currency) {
      params = params.set('currency', filters.currency);
    }
    if (filters?.q) {
      params = params.set('q', filters.q);
    }
    return params;
  }

  private unwrapProposalObject(raw: unknown): Record<string, unknown> {
    const obj = asRecord(raw);
    if (obj['proposal'] && typeof obj['proposal'] === 'object') {
      return asRecord(obj['proposal']);
    }
    return obj;
  }

  private toApiClientError(error: unknown): ApiClientError {
    if (error instanceof ApiClientError) {
      return error;
    }
    if (error instanceof HttpErrorResponse) {
      const envelope = asRecord(error.error) as Partial<ApiErrorEnvelope>;
      const isNetworkError = error.status === 0;
      const message =
        typeof envelope.error === 'string' && envelope.error.trim()
          ? envelope.error
          : error.message || 'API request failed.';
      const code =
        typeof envelope.code === 'string' && envelope.code.trim()
          ? envelope.code
          : isNetworkError
            ? 'network_error'
            : `http_${error.status || 500}`;
      const details = asRecord(envelope.details);
      return new ApiClientError({
        message,
        status: error.status,
        code,
        details,
        isNetworkError,
      });
    }
    return new ApiClientError({
      message: error instanceof Error ? error.message : 'Unexpected API error.',
      status: 0,
      code: 'unexpected_error',
      isNetworkError: true,
    });
  }
}
