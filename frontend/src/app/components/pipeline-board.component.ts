import { Component, computed, input, output, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import {
  DealStatus,
  Locale,
  Proposal,
  formatCurrency,
  getStatusLabel,
} from '../models/proposal.model';

type FilterStatus = 'all' | DealStatus;

@Component({
  selector: 'app-pipeline-board',
  standalone: true,
  imports: [CommonModule],
  template: `
    <div class="board">
      <!-- Page Header -->
      <header class="board-header">
        <div>
          <h1 class="page-title">
            {{ locale() === 'fr' ? 'Pipeline Commercial' : 'Sales Pipeline' }}
          </h1>
          <p class="page-subtitle">
            {{
              locale() === 'fr'
                ? 'Suivez vos propositions générées, signatures clients et acomptes 30% en temps réel.'
                : 'Track AI-structured proposals, client e-signatures, and 30% kickoff deposits.'
            }}
          </p>
        </div>
        <button type="button" class="btn btn-primary" (click)="newCall.emit()">
          <span>+</span>
          <span>
            {{ locale() === 'fr' ? 'Nouvel Appel → Devis' : 'New Call → Proposal' }}
          </span>
        </button>
      </header>

      <!-- 4 KPI Cards -->
      <section class="kpi-grid" aria-label="Pipeline metrics">
        <article class="card kpi-card">
          <div class="kpi-label">
            {{ locale() === 'fr' ? 'Pipeline Actif' : 'Active Pipeline' }}
          </div>
          <div class="kpi-value tabular-nums">
            {{ formatEur(activePipelineEur()) }}
          </div>
          <div class="kpi-meta tabular-nums">
            {{ activeCount() }}
            {{ locale() === 'fr' ? 'dossiers en cours' : 'open deals' }}
          </div>
        </article>

        <article class="card kpi-card">
          <div class="kpi-label">
            {{ locale() === 'fr' ? 'Revenus Signés' : 'Signed Revenue' }}
          </div>
          <div class="kpi-value kpi-value--emerald tabular-nums">
            {{ formatEur(signedRevenueEur()) }}
          </div>
          <div class="kpi-meta tabular-nums">
            {{ signedCount() }}
            {{ locale() === 'fr' ? 'contrats conclus' : 'closed-won deals' }}
          </div>
        </article>

        <article class="card kpi-card">
          <div class="kpi-label">
            {{ locale() === 'fr' ? 'Taux de Closing' : 'Close Rate' }}
          </div>
          <div class="kpi-value tabular-nums">{{ closingRate() }}%</div>
          <div class="kpi-meta tabular-nums">
            {{ signedCount() }} / {{ proposals().length }}
            {{ locale() === 'fr' ? 'propositions signées' : 'proposals signed' }}
          </div>
        </article>

        <article class="card kpi-card">
          <div class="kpi-label">
            {{ locale() === 'fr' ? 'Acomptes' : 'Deposits Collected' }}
          </div>
          <div class="kpi-value kpi-value--indigo tabular-nums">
            {{ formatEur(depositsCollectedEur()) }}
          </div>
          <div class="kpi-meta tabular-nums">
            {{ paidCount() }}
            {{ locale() === 'fr' ? 'acomptes 30% encaissés' : '30% deposits paid' }}
          </div>
        </article>
      </section>

      <!-- Filter Pills -->
      <section class="filter-bar">
        <div class="filter-pills" role="tablist">
          @for (filter of statusFilters; track filter) {
            <button
              type="button"
              role="tab"
              [attr.aria-selected]="selectedStatus() === filter"
              class="filter-pill"
              [class.filter-pill--active]="selectedStatus() === filter"
              (click)="selectedStatus.set(filter)"
            >
              <span>{{ filterLabel(filter) }}</span>
              <span class="pill-count tabular-nums">{{ countByFilter(filter) }}</span>
            </button>
          }
        </div>
        <div class="results-count tabular-nums">
          {{ filteredProposals().length }}
          {{ locale() === 'fr' ? 'résultats' : 'deals' }}
        </div>
      </section>

      <!-- Linear-Style Deal Rows -->
      <section class="card deal-table">
        <div class="deal-table-head">
          <span>{{ locale() === 'fr' ? 'Référence & Projet' : 'Reference & Proposal' }}</span>
          <span>{{ locale() === 'fr' ? 'Client' : 'Client' }}</span>
          <span>{{ locale() === 'fr' ? 'Statut' : 'Status' }}</span>
          <span class="align-right">{{ locale() === 'fr' ? 'Montant HT' : 'Deal Value' }}</span>
          <span class="align-right">{{ locale() === 'fr' ? 'Acompte 30%' : '30% Deposit' }}</span>
          <span class="align-right"></span>
        </div>

        @if (filteredProposals().length === 0) {
          <div class="empty-state">
            <p class="empty-title">
              {{
                locale() === 'fr'
                  ? 'Aucune proposition dans ce statut.'
                  : 'No proposals match this status.'
              }}
            </p>
            <button
              type="button"
              class="btn btn-secondary"
              (click)="selectedStatus.set('all')"
            >
              {{ locale() === 'fr' ? 'Afficher tout le pipeline' : 'Show all deals' }}
            </button>
          </div>
        } @else {
          @for (proposal of filteredProposals(); track proposal.id) {
            <div
              class="deal-row"
              role="button"
              tabindex="0"
              (click)="selectProposal.emit(proposal)"
              (keydown.enter)="selectProposal.emit(proposal)"
              (keydown.space)="$event.preventDefault(); selectProposal.emit(proposal)"
            >
              <div class="deal-primary">
                <span class="deal-ref font-mono">{{ proposal.reference }}</span>
                <span class="deal-title">{{ proposal.title }}</span>
              </div>

              <div class="deal-client">
                <span class="client-company">{{ proposal.client_company }}</span>
                <span class="client-name">{{ proposal.client_name }}</span>
              </div>

              <div>
                <span class="status-pill" [ngClass]="'status-' + proposal.status">
                  <span class="status-dot"></span>
                  <span>{{ statusText(proposal.status) }}</span>
                </span>
              </div>

              <div class="deal-amount tabular-nums align-right">
                {{ formatAmount(proposal.total_amount, proposal.currency) }}
              </div>

              <div class="deal-deposit tabular-nums align-right">
                <span [class.deposit-paid]="proposal.deposit_paid">
                  {{ formatAmount(proposal.deposit_amount, proposal.currency) }}
                </span>
              </div>

              <div class="deal-action align-right">
                <span class="row-link">
                  {{ locale() === 'fr' ? 'Ouvrir' : 'Open' }} →
                </span>
              </div>
            </div>
          }
        }
      </section>
    </div>
  `,
  styles: [
    `
      .board {
        display: flex;
        flex-direction: column;
        gap: 20px;
      }

      .board-header {
        display: flex;
        align-items: flex-end;
        justify-content: space-between;
        gap: 16px;
        flex-wrap: wrap;
      }

      .page-title {
        font-size: 22px;
        font-weight: 600;
        letter-spacing: -0.02em;
        color: var(--ink-primary);
      }

      .page-subtitle {
        margin-top: 4px;
        font-size: 13.5px;
        color: var(--ink-secondary);
      }

      .kpi-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 14px;
      }

      .kpi-card {
        padding: 18px 20px;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .kpi-label {
        font-size: 12px;
        font-weight: 500;
        color: var(--ink-muted);
        text-transform: uppercase;
        letter-spacing: 0.04em;
      }

      .kpi-value {
        font-size: 24px;
        font-weight: 600;
        letter-spacing: -0.02em;
        color: var(--ink-primary);
      }

      .kpi-value--emerald {
        color: var(--accent-emerald);
      }

      .kpi-value--indigo {
        color: var(--accent-indigo);
      }

      .kpi-meta {
        font-size: 12px;
        color: var(--ink-secondary);
      }

      .filter-bar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        flex-wrap: wrap;
      }

      .filter-pills {
        display: flex;
        align-items: center;
        gap: 6px;
        flex-wrap: wrap;
      }

      .filter-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 6px 11px;
        border-radius: var(--radius-pill);
        border: 1px solid var(--border-hairline);
        background: var(--bg-surface);
        color: var(--ink-secondary);
        font-size: 12.5px;
        font-weight: 500;
        transition:
          background-color var(--motion-base) var(--ease-standard),
          border-color var(--motion-base) var(--ease-standard),
          color var(--motion-base) var(--ease-standard);
      }

      .filter-pill:hover {
        border-color: var(--border-strong);
        color: var(--ink-primary);
      }

      .filter-pill--active {
        background: var(--ink-primary);
        border-color: var(--ink-primary);
        color: var(--ink-on-accent);
      }

      .filter-pill--active .pill-count {
        background: var(--pill-active-badge-bg);
        color: var(--ink-on-accent);
      }

      .pill-count {
        padding: 1px 6px;
        border-radius: var(--radius-pill);
        background: var(--bg-subtle);
        color: var(--ink-secondary);
        font-size: 11px;
      }

      .results-count {
        font-size: 12.5px;
        color: var(--ink-muted);
      }

      .deal-table {
        overflow: hidden;
      }

      .deal-table-head,
      .deal-row {
        display: grid;
        grid-template-columns: minmax(220px, 2.2fr) minmax(150px, 1.2fr) 130px 125px 125px 76px;
        align-items: center;
        gap: 16px;
        padding: 0 20px;
      }

      .deal-table-head {
        height: 40px;
        background: var(--bg-surface-muted);
        border-bottom: 1px solid var(--border-hairline);
        font-size: 11.5px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: var(--ink-muted);
      }

      .deal-row {
        min-height: 62px;
        padding-top: 12px;
        padding-bottom: 12px;
        border-bottom: 1px solid var(--border-hairline);
        cursor: pointer;
        transition: background-color var(--motion-fast) var(--ease-standard);
      }

      .deal-row:last-child {
        border-bottom: none;
      }

      .deal-row:hover {
        background: var(--bg-surface-hover);
      }

      .deal-row:focus-visible {
        outline: var(--focus-outline-width) solid var(--accent-indigo);
        outline-offset: -2px;
      }

      @media (prefers-reduced-motion: reduce) {
        .filter-pill,
        .deal-row {
          transition: none;
        }
      }

      .deal-primary {
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 0;
      }

      .deal-ref {
        font-size: 11.5px;
        color: var(--ink-muted);
      }

      .deal-title {
        font-size: 13.5px;
        font-weight: 500;
        color: var(--ink-primary);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }

      .deal-client {
        display: flex;
        flex-direction: column;
        gap: 2px;
        min-width: 0;
      }

      .client-company {
        font-size: 13px;
        font-weight: 500;
        color: var(--ink-primary);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
      }

      .client-name {
        font-size: 12px;
        color: var(--ink-muted);
      }

      .deal-amount {
        font-size: 13.5px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .deal-deposit {
        font-size: 12.5px;
        color: var(--ink-secondary);
      }

      .deposit-paid {
        color: var(--accent-emerald);
        font-weight: 600;
      }

      .row-link {
        font-size: 12.5px;
        font-weight: 500;
        color: var(--accent-indigo);
      }

      .align-right {
        text-align: right;
      }

      .empty-state {
        padding: 40px 20px;
        text-align: center;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 12px;
      }

      .empty-title {
        color: var(--ink-secondary);
        font-size: 13.5px;
      }

      @media (max-width: 960px) {
        .kpi-grid {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }

        .deal-table-head {
          display: none;
        }

        .deal-row {
          grid-template-columns: 1fr auto;
          gap: 8px 16px;
        }

        .deal-deposit,
        .deal-action {
          display: none;
        }
      }

      @media (max-width: 560px) {
        .kpi-grid {
          grid-template-columns: 1fr;
        }
      }
    `,
  ],
})
export class PipelineBoardComponent {
  readonly proposals = input.required<Proposal[]>();
  readonly locale = input<Locale>('fr');

  readonly selectProposal = output<Proposal>();
  readonly newCall = output<void>();

  readonly selectedStatus = signal<FilterStatus>('all');
  readonly statusFilters: FilterStatus[] = ['all', 'draft', 'sent', 'viewed', 'signed', 'paid'];

  readonly filteredProposals = computed(() => {
    const filter = this.selectedStatus();
    const list = this.proposals();
    if (filter === 'all') {
      return list;
    }
    return list.filter((p) => p.status === filter);
  });

  readonly activeCount = computed(
    () =>
      this.proposals().filter(
        (p) => p.status === 'draft' || p.status === 'sent' || p.status === 'viewed'
      ).length
  );

  readonly signedCount = computed(
    () => this.proposals().filter((p) => p.status === 'signed' || p.status === 'paid').length
  );

  readonly paidCount = computed(
    () => this.proposals().filter((p) => p.deposit_paid || p.status === 'paid').length
  );

  readonly activePipelineEur = computed(() =>
    this.proposals()
      .filter((p) => p.status === 'draft' || p.status === 'sent' || p.status === 'viewed')
      .reduce((sum, p) => sum + this.toEurEquivalent(p.total_amount, p.currency), 0)
  );

  readonly signedRevenueEur = computed(() =>
    this.proposals()
      .filter((p) => p.status === 'signed' || p.status === 'paid')
      .reduce((sum, p) => sum + this.toEurEquivalent(p.total_amount, p.currency), 0)
  );

  readonly depositsCollectedEur = computed(() =>
    this.proposals()
      .filter((p) => p.deposit_paid || p.status === 'paid')
      .reduce((sum, p) => sum + this.toEurEquivalent(p.deposit_amount, p.currency), 0)
  );

  readonly closingRate = computed(() => {
    const total = this.proposals().length;
    if (total === 0) {
      return 0;
    }
    return Math.round((this.signedCount() / total) * 100);
  });

  filterLabel(filter: FilterStatus): string {
    if (filter === 'all') {
      return this.locale() === 'fr' ? 'Tous' : 'All';
    }
    return getStatusLabel(filter, this.locale());
  }

  statusText(status: DealStatus): string {
    return getStatusLabel(status, this.locale());
  }

  countByFilter(filter: FilterStatus): number {
    if (filter === 'all') {
      return this.proposals().length;
    }
    return this.proposals().filter((p) => p.status === filter).length;
  }

  formatAmount(amount: number, currency: Proposal['currency']): string {
    return formatCurrency(amount, currency);
  }

  formatEur(amount: number): string {
    return formatCurrency(amount, 'EUR');
  }

  private toEurEquivalent(amount: number, currency: Proposal['currency']): number {
    if (currency === 'USD') {
      return Math.round(amount * 0.92);
    }
    if (currency === 'XOF' || currency === 'XAF') {
      return Math.round(amount / 655.957);
    }
    return amount;
  }
}
