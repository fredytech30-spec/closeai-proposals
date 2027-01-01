import { Component, computed, input, output, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import {
  DealStatus,
  Locale,
  Proposal,
  formatCurrency,
  getStatusLabel,
} from '../models/proposal.model';
import {
  DEFAULT_SORT_CRITERIA,
  FilterCurrency,
  FilterStatus,
  SortColumn,
  SortCriterion,
  SortIndicator,
  countProposalsByStatus,
  filterProposals,
  getSortIndicator,
  sortProposals,
  toEurEquivalent,
  toggleSortCriterion,
} from '../features/pipeline/pipeline-board.utils';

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
          <span aria-hidden="true">+</span>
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

      <!-- Real-Time Search, Currency & Status Filter Toolbar -->
      <section class="toolbar-panel" [attr.aria-label]="locale() === 'fr' ? 'Filtres pipeline' : 'Pipeline filters'">
        <div class="search-controls">
          <div class="search-input-wrap">
            <svg
              class="search-icon"
              viewBox="0 0 20 20"
              fill="none"
              aria-hidden="true"
            >
              <circle cx="9" cy="9" r="5.75" stroke="currentColor" stroke-width="1.6" />
              <path
                d="M13.5 13.5L17 17"
                stroke="currentColor"
                stroke-width="1.6"
                stroke-linecap="round"
              />
            </svg>
            <input
              type="search"
              class="input search-input"
              [value]="searchQuery()"
              [placeholder]="
                locale() === 'fr'
                  ? 'Rechercher référence, client, société ou titre…'
                  : 'Search reference, client, company, or title…'
              "
              [attr.aria-label]="
                locale() === 'fr'
                  ? 'Rechercher dans le pipeline'
                  : 'Search proposals in pipeline'
              "
              (input)="onSearchInput($event)"
              (keydown.escape)="clearSearch()"
            />
            @if (searchQuery().trim().length > 0) {
              <button
                type="button"
                class="search-clear-btn"
                [attr.aria-label]="locale() === 'fr' ? 'Effacer la recherche' : 'Clear search'"
                (click)="clearSearch()"
              >
                ×
              </button>
            }
          </div>

          <div class="currency-filter">
            <label class="sr-only" for="pipeline-currency-filter">
              {{ locale() === 'fr' ? 'Filtrer par devise' : 'Filter by currency' }}
            </label>
            <select
              id="pipeline-currency-filter"
              class="select currency-select"
              [value]="selectedCurrency()"
              (change)="onCurrencyChange($event)"
            >
              <option value="all">
                {{ locale() === 'fr' ? 'Toutes devises' : 'All currencies' }}
              </option>
              <option value="EUR">EUR (€)</option>
              <option value="USD">USD ($)</option>
              <option value="XAF">FCFA (XAF/XOF)</option>
            </select>
          </div>
        </div>

        <div class="filter-bar">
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

          <div class="filter-summary">
            @if (hasCustomSort()) {
              <button
                type="button"
                class="sort-reset-pill"
                [title]="
                  locale() === 'fr'
                    ? 'Réinitialiser le tri par date'
                    : 'Reset sort to newest first'
                "
                (click)="resetSort()"
              >
                <span>{{ sortSummaryText() }}</span>
                <span aria-hidden="true">×</span>
              </button>
            }
            <div class="results-count tabular-nums">
              {{ sortedProposals().length }}
              {{ locale() === 'fr' ? 'résultats' : 'deals' }}
            </div>
          </div>
        </div>
      </section>

      <!-- Linear-Style Deal Table with Multi-Column Sort & Quick Actions -->
      <section class="card deal-table" [attr.aria-busy]="loading()">
        <div class="deal-table-head" role="row">
          <div role="columnheader" [attr.aria-sort]="ariaSortFor('reference')">
            <button
              type="button"
              class="sort-header-btn"
              [class.sort-header-btn--active]="sortIndicator('reference').active"
              [title]="sortHint()"
              (click)="onHeaderSort('reference', $event)"
            >
              <span>{{ locale() === 'fr' ? 'Référence & Projet' : 'Reference & Proposal' }}</span>
              <span class="sort-badge" aria-hidden="true">
                @if (sortIndicator('reference'); as ind) {
                  @if (ind.active) {
                    <span class="sort-arrow">{{ ind.direction === 'asc' ? '▲' : '▼' }}</span>
                    @if (ind.priority !== null) {
                      <span class="sort-priority tabular-nums">{{ ind.priority }}</span>
                    }
                  } @else {
                    <span class="sort-idle">↕</span>
                  }
                }
              </span>
            </button>
          </div>

          <div role="columnheader" [attr.aria-sort]="ariaSortFor('client')">
            <button
              type="button"
              class="sort-header-btn"
              [class.sort-header-btn--active]="sortIndicator('client').active"
              [title]="sortHint()"
              (click)="onHeaderSort('client', $event)"
            >
              <span>{{ locale() === 'fr' ? 'Client' : 'Client' }}</span>
              <span class="sort-badge" aria-hidden="true">
                @if (sortIndicator('client'); as ind) {
                  @if (ind.active) {
                    <span class="sort-arrow">{{ ind.direction === 'asc' ? '▲' : '▼' }}</span>
                    @if (ind.priority !== null) {
                      <span class="sort-priority tabular-nums">{{ ind.priority }}</span>
                    }
                  } @else {
                    <span class="sort-idle">↕</span>
                  }
                }
              </span>
            </button>
          </div>

          <div role="columnheader" [attr.aria-sort]="ariaSortFor('status')">
            <button
              type="button"
              class="sort-header-btn"
              [class.sort-header-btn--active]="sortIndicator('status').active"
              [title]="sortHint()"
              (click)="onHeaderSort('status', $event)"
            >
              <span>{{ locale() === 'fr' ? 'Statut' : 'Status' }}</span>
              <span class="sort-badge" aria-hidden="true">
                @if (sortIndicator('status'); as ind) {
                  @if (ind.active) {
                    <span class="sort-arrow">{{ ind.direction === 'asc' ? '▲' : '▼' }}</span>
                    @if (ind.priority !== null) {
                      <span class="sort-priority tabular-nums">{{ ind.priority }}</span>
                    }
                  } @else {
                    <span class="sort-idle">↕</span>
                  }
                }
              </span>
            </button>
          </div>

          <div class="align-right" role="columnheader" [attr.aria-sort]="ariaSortFor('amount')">
            <button
              type="button"
              class="sort-header-btn sort-header-btn--right"
              [class.sort-header-btn--active]="sortIndicator('amount').active"
              [title]="sortHint()"
              (click)="onHeaderSort('amount', $event)"
            >
              <span>{{ locale() === 'fr' ? 'Montant HT' : 'Deal Value' }}</span>
              <span class="sort-badge" aria-hidden="true">
                @if (sortIndicator('amount'); as ind) {
                  @if (ind.active) {
                    <span class="sort-arrow">{{ ind.direction === 'asc' ? '▲' : '▼' }}</span>
                    @if (ind.priority !== null) {
                      <span class="sort-priority tabular-nums">{{ ind.priority }}</span>
                    }
                  } @else {
                    <span class="sort-idle">↕</span>
                  }
                }
              </span>
            </button>
          </div>

          <div class="align-right" role="columnheader" [attr.aria-sort]="ariaSortFor('deposit')">
            <button
              type="button"
              class="sort-header-btn sort-header-btn--right"
              [class.sort-header-btn--active]="sortIndicator('deposit').active"
              [title]="sortHint()"
              (click)="onHeaderSort('deposit', $event)"
            >
              <span>{{ locale() === 'fr' ? 'Acompte 30%' : '30% Deposit' }}</span>
              <span class="sort-badge" aria-hidden="true">
                @if (sortIndicator('deposit'); as ind) {
                  @if (ind.active) {
                    <span class="sort-arrow">{{ ind.direction === 'asc' ? '▲' : '▼' }}</span>
                    @if (ind.priority !== null) {
                      <span class="sort-priority tabular-nums">{{ ind.priority }}</span>
                    }
                  } @else {
                    <span class="sort-idle">↕</span>
                  }
                }
              </span>
            </button>
          </div>

          <div class="align-right" role="columnheader">
            <span>{{ locale() === 'fr' ? 'Actions' : 'Actions' }}</span>
          </div>
        </div>

        @if (loading() && proposals().length === 0) {
          <div
            class="skeleton-rows"
            role="status"
            aria-live="polite"
            [attr.aria-label]="locale() === 'fr' ? 'Chargement du pipeline' : 'Loading pipeline'"
          >
            @for (idx of skeletonPlaceholders; track idx) {
              <div class="deal-row skeleton-row">
                <div class="skeleton-stack">
                  <div class="skeleton skeleton-line skeleton-w-sm"></div>
                  <div class="skeleton skeleton-line skeleton-w-lg"></div>
                </div>
                <div class="skeleton-stack">
                  <div class="skeleton skeleton-line skeleton-w-md"></div>
                  <div class="skeleton skeleton-line skeleton-w-sm"></div>
                </div>
                <div class="skeleton skeleton-pill"></div>
                <div class="skeleton skeleton-line skeleton-w-sm"></div>
                <div class="skeleton skeleton-line skeleton-w-sm"></div>
                <div class="skeleton skeleton-line skeleton-w-md"></div>
              </div>
            }
          </div>
        } @else if (sortedProposals().length === 0) {
          @if (proposals().length === 0) {
            <!-- Illustrated Empty Pipeline State -->
            <div class="empty-state">
              <div class="empty-illustration" aria-hidden="true">
                <svg viewBox="0 0 96 76" fill="none" class="empty-svg">
                  <rect
                    x="16"
                    y="10"
                    width="64"
                    height="56"
                    rx="10"
                    class="svg-card-surface"
                    stroke-width="1.5"
                  />
                  <rect x="26" y="22" width="24" height="5" rx="2.5" class="svg-accent-fill" />
                  <rect x="26" y="34" width="44" height="4" rx="2" class="svg-muted-fill" />
                  <rect x="26" y="43" width="34" height="4" rx="2" class="svg-muted-fill" />
                  <circle cx="72" cy="18" r="10" class="svg-badge-bg" />
                  <path
                    d="M72 13.5V22.5M67.5 18H76.5"
                    class="svg-badge-stroke"
                    stroke-width="1.8"
                    stroke-linecap="round"
                  />
                </svg>
              </div>
              <h2 class="empty-heading">
                {{
                  locale() === 'fr'
                    ? 'Votre pipeline commercial est prêt'
                    : 'Your sales pipeline is ready'
                }}
              </h2>
              <p class="empty-title">
                {{
                  locale() === 'fr'
                    ? 'Transformez vos notes d’appel découverte en proposition structurée avec jalons 30/40/30 et signature électronique.'
                    : 'Turn raw discovery call notes into a structured proposal with 30/40/30 milestones and e-signature.'
                }}
              </p>
              <button
                type="button"
                class="btn btn-primary"
                (click)="newCall.emit()"
              >
                <span aria-hidden="true">+</span>
                <span>
                  {{ locale() === 'fr' ? 'Nouvel Appel → Devis' : 'New Call → Proposal' }}
                </span>
              </button>
            </div>
          } @else {
            <!-- Illustrated Filtered Empty State -->
            <div class="empty-state">
              <div class="empty-illustration" aria-hidden="true">
                <svg viewBox="0 0 96 76" fill="none" class="empty-svg">
                  <rect
                    x="14"
                    y="14"
                    width="52"
                    height="46"
                    rx="9"
                    class="svg-card-surface"
                    stroke-width="1.5"
                  />
                  <rect x="24" y="26" width="26" height="4" rx="2" class="svg-muted-fill" />
                  <rect x="24" y="36" width="20" height="4" rx="2" class="svg-muted-fill" />
                  <circle cx="62" cy="46" r="14" class="svg-badge-bg" stroke-width="1.5" />
                  <path
                    d="M72 56L81 65"
                    class="svg-badge-stroke"
                    stroke-width="2.2"
                    stroke-linecap="round"
                  />
                  <path
                    d="M57.5 41.5L66.5 50.5M66.5 41.5L57.5 50.5"
                    class="svg-badge-stroke"
                    stroke-width="1.75"
                    stroke-linecap="round"
                  />
                </svg>
              </div>
              <h2 class="empty-heading">
                {{
                  locale() === 'fr'
                    ? 'Aucune proposition correspondante'
                    : 'No matching proposals'
                }}
              </h2>
              <p class="empty-title">
                {{
                  locale() === 'fr'
                    ? 'Essayez d’élargir votre recherche ou de réinitialiser les filtres actifs.'
                    : 'Try broadening your search query or clearing the active filters.'
                }}
              </p>
              <button
                type="button"
                class="btn btn-secondary"
                (click)="resetFilters()"
              >
                {{ locale() === 'fr' ? 'Réinitialiser les filtres' : 'Reset all filters' }}
              </button>
            </div>
          }
        } @else {
          @for (proposal of sortedProposals(); track proposal.id) {
            <div
              class="deal-row"
              [class.deal-row--busy]="busyProposalId() === proposal.id"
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

              <div
                class="deal-actions align-right"
                (click)="$event.stopPropagation()"
                (keydown.enter)="$event.stopPropagation()"
                (keydown.space)="$event.stopPropagation()"
              >
                @if (pendingDeleteId() === proposal.id) {
                  <div class="confirm-delete-group" (keydown.escape)="cancelDelete($event)">
                    <button
                      type="button"
                      class="quick-action-btn quick-action-btn--danger"
                      [disabled]="busyProposalId() === proposal.id"
                      (click)="confirmDelete($event, proposal)"
                    >
                      {{ locale() === 'fr' ? 'Supprimer' : 'Confirm' }}
                    </button>
                    <button
                      type="button"
                      class="quick-action-btn"
                      (click)="cancelDelete($event)"
                    >
                      ×
                    </button>
                  </div>
                } @else {
                  @if (proposal.status === 'draft') {
                    <button
                      type="button"
                      class="quick-icon-btn"
                      [disabled]="busyProposalId() === proposal.id"
                      [title]="locale() === 'fr' ? 'Marquer Envoyé' : 'Mark as Sent'"
                      [attr.aria-label]="
                        (locale() === 'fr' ? 'Marquer Envoyé ' : 'Mark as Sent ') +
                        proposal.reference
                      "
                      (click)="onQuickSend($event, proposal)"
                    >
                      <svg viewBox="0 0 16 16" fill="none" class="action-svg" aria-hidden="true">
                        <path
                          d="M14 2L7.5 8.5M14 2L9.8 14L7.5 8.5L2 6.2L14 2Z"
                          stroke="currentColor"
                          stroke-width="1.4"
                          stroke-linecap="round"
                          stroke-linejoin="round"
                        />
                      </svg>
                    </button>
                  }

                  <button
                    type="button"
                    class="quick-icon-btn"
                    [title]="locale() === 'fr' ? 'Copier lien client' : 'Copy client link'"
                    [attr.aria-label]="
                      (locale() === 'fr' ? 'Copier le lien client de ' : 'Copy client link for ') +
                      proposal.reference
                    "
                    (click)="onQuickCopyLink($event, proposal)"
                  >
                    <svg viewBox="0 0 16 16" fill="none" class="action-svg" aria-hidden="true">
                      <path
                        d="M6.5 9.5L9.5 6.5M5.2 7.2L3.9 8.5A2.5 2.5 0 0 0 7.4 12L8.7 10.7M7.3 5.3L8.6 4A2.5 2.5 0 1 1 12.1 7.5L10.8 8.8"
                        stroke="currentColor"
                        stroke-width="1.4"
                        stroke-linecap="round"
                      />
                    </svg>
                  </button>

                  <button
                    type="button"
                    class="quick-icon-btn"
                    [disabled]="busyProposalId() === proposal.id"
                    [title]="locale() === 'fr' ? 'Dupliquer' : 'Duplicate'"
                    [attr.aria-label]="
                      (locale() === 'fr' ? 'Dupliquer ' : 'Duplicate ') + proposal.reference
                    "
                    (click)="onQuickDuplicate($event, proposal)"
                  >
                    <svg viewBox="0 0 16 16" fill="none" class="action-svg" aria-hidden="true">
                      <rect
                        x="5.5"
                        y="5.5"
                        width="7.5"
                        height="8"
                        rx="1.5"
                        stroke="currentColor"
                        stroke-width="1.4"
                      />
                      <path
                        d="M10.5 5.5V3.8A1.3 1.3 0 0 0 9.2 2.5H4.3A1.3 1.3 0 0 0 3 3.8V9.2A1.3 1.3 0 0 0 4.3 10.5H5.5"
                        stroke="currentColor"
                        stroke-width="1.4"
                      />
                    </svg>
                  </button>

                  <button
                    type="button"
                    class="quick-icon-btn quick-icon-btn--rose"
                    [disabled]="busyProposalId() === proposal.id"
                    [title]="locale() === 'fr' ? 'Supprimer' : 'Delete'"
                    [attr.aria-label]="
                      (locale() === 'fr' ? 'Supprimer ' : 'Delete ') + proposal.reference
                    "
                    (click)="requestDelete($event, proposal.id)"
                  >
                    <svg viewBox="0 0 16 16" fill="none" class="action-svg" aria-hidden="true">
                      <path
                        d="M3.2 4.5H12.8M6 4.5V3.2A.7.7 0 0 1 6.7 2.5H9.3A.7.7 0 0 1 10 3.2V4.5M5 4.5L5.5 12.6A1 1 0 0 0 6.5 13.5H9.5A1 1 0 0 0 10.5 12.6L11 4.5"
                        stroke="currentColor"
                        stroke-width="1.4"
                        stroke-linecap="round"
                        stroke-linejoin="round"
                      />
                    </svg>
                  </button>

                  <button
                    type="button"
                    class="row-open-btn"
                    (click)="onQuickOpen($event, proposal)"
                  >
                    {{ locale() === 'fr' ? 'Ouvrir' : 'Open' }} →
                  </button>
                }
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

      .toolbar-panel {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }

      .search-controls {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
      }

      .search-input-wrap {
        position: relative;
        flex: 1 1 280px;
        display: flex;
        align-items: center;
      }

      .search-icon {
        position: absolute;
        left: 12px;
        width: 16px;
        height: 16px;
        color: var(--ink-muted);
        pointer-events: none;
      }

      .search-input {
        padding-left: 36px;
        padding-right: 34px;
      }

      .search-clear-btn {
        position: absolute;
        right: 8px;
        width: 22px;
        height: 22px;
        border: none;
        border-radius: var(--radius-pill);
        background: var(--bg-subtle);
        color: var(--ink-secondary);
        font-size: 14px;
        line-height: 1;
        display: grid;
        place-items: center;
        transition: background-color var(--motion-fast) var(--ease-standard);
      }

      .search-clear-btn:hover {
        background: var(--border-hairline);
        color: var(--ink-primary);
      }

      .currency-filter {
        flex: 0 0 175px;
      }

      .currency-select {
        font-size: 13px;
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

      .filter-summary {
        display: inline-flex;
        align-items: center;
        gap: 10px;
      }

      .sort-reset-pill {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: var(--radius-pill);
        border: 1px solid var(--border-indigo);
        background: var(--accent-indigo-soft);
        color: var(--accent-indigo);
        font-size: 11.5px;
        font-weight: 500;
        transition: background-color var(--motion-fast) var(--ease-standard);
      }

      .sort-reset-pill:hover {
        background: var(--bg-subtle);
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
        grid-template-columns: minmax(200px, 2fr) minmax(140px, 1.15fr) 124px 118px 118px 186px;
        align-items: center;
        gap: 14px;
        padding: 0 20px;
      }

      .deal-table-head {
        height: 42px;
        background: var(--bg-surface-muted);
        border-bottom: 1px solid var(--border-hairline);
        font-size: 11.5px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: var(--ink-muted);
      }

      .sort-header-btn {
        display: inline-flex;
        align-items: center;
        gap: 5px;
        border: none;
        background: transparent;
        padding: 4px 6px;
        margin-left: -6px;
        border-radius: var(--radius-xs);
        color: var(--ink-muted);
        font-size: 11.5px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        transition:
          color var(--motion-fast) var(--ease-standard),
          background-color var(--motion-fast) var(--ease-standard);
      }

      .sort-header-btn--right {
        margin-left: 0;
        margin-right: -6px;
      }

      .sort-header-btn:hover {
        color: var(--ink-primary);
        background: var(--bg-subtle);
      }

      .sort-header-btn--active {
        color: var(--accent-indigo);
      }

      .sort-badge {
        display: inline-flex;
        align-items: center;
        gap: 2px;
        font-size: 10px;
      }

      .sort-idle {
        opacity: 0.45;
      }

      .sort-priority {
        display: inline-grid;
        place-items: center;
        width: 14px;
        height: 14px;
        border-radius: var(--radius-pill);
        background: var(--accent-indigo-soft);
        color: var(--accent-indigo);
        font-size: 9.5px;
        font-weight: 700;
      }

      .deal-row {
        min-height: 64px;
        padding-top: 12px;
        padding-bottom: 12px;
        border-bottom: 1px solid var(--border-hairline);
        cursor: pointer;
        transition:
          background-color var(--motion-fast) var(--ease-standard),
          opacity var(--motion-fast) var(--ease-standard);
      }

      .deal-row:last-child {
        border-bottom: none;
      }

      .deal-row:hover {
        background: var(--bg-surface-hover);
      }

      .deal-row--busy {
        opacity: 0.65;
      }

      .deal-row:focus-visible {
        outline: var(--focus-outline-width) solid var(--accent-indigo);
        outline-offset: -2px;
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
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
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

      .deal-actions {
        display: inline-flex;
        align-items: center;
        justify-content: flex-end;
        gap: 4px;
      }

      .quick-icon-btn {
        width: 28px;
        height: 28px;
        border: 1px solid transparent;
        border-radius: var(--radius-sm);
        background: transparent;
        color: var(--ink-secondary);
        display: grid;
        place-items: center;
        transition:
          background-color var(--motion-fast) var(--ease-standard),
          border-color var(--motion-fast) var(--ease-standard),
          color var(--motion-fast) var(--ease-standard);
      }

      .quick-icon-btn:hover:not(:disabled) {
        background: var(--bg-subtle);
        border-color: var(--border-hairline);
        color: var(--ink-primary);
      }

      .quick-icon-btn--rose:hover:not(:disabled) {
        background: var(--accent-rose-soft);
        border-color: var(--border-rose);
        color: var(--accent-rose);
      }

      .quick-icon-btn:disabled {
        opacity: 0.45;
        cursor: not-allowed;
      }

      .action-svg {
        width: 14px;
        height: 14px;
      }

      .confirm-delete-group {
        display: inline-flex;
        align-items: center;
        gap: 4px;
      }

      .quick-action-btn {
        border: 1px solid var(--border-hairline);
        background: var(--bg-surface);
        color: var(--ink-secondary);
        border-radius: var(--radius-sm);
        padding: 4px 8px;
        font-size: 11.5px;
        font-weight: 600;
        transition: background-color var(--motion-fast) var(--ease-standard);
      }

      .quick-action-btn:hover:not(:disabled) {
        background: var(--bg-subtle);
        color: var(--ink-primary);
      }

      .quick-action-btn--danger {
        border-color: var(--border-rose);
        background: var(--accent-rose-soft);
        color: var(--accent-rose);
      }

      .quick-action-btn--danger:hover:not(:disabled) {
        background: var(--accent-rose);
        color: var(--ink-on-accent);
      }

      .row-open-btn {
        border: none;
        background: transparent;
        padding: 4px 6px;
        border-radius: var(--radius-sm);
        font-size: 12.5px;
        font-weight: 500;
        color: var(--accent-indigo);
        white-space: nowrap;
        transition: background-color var(--motion-fast) var(--ease-standard);
      }

      .row-open-btn:hover {
        background: var(--accent-indigo-soft);
      }

      .align-right {
        text-align: right;
      }

      .skeleton-row {
        cursor: default;
      }

      .skeleton-stack {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .skeleton-w-sm {
        width: 72px;
      }

      .skeleton-w-md {
        width: 110px;
      }

      .skeleton-w-lg {
        width: 180px;
      }

      .skeleton-pill {
        width: 84px;
        height: 22px;
        border-radius: var(--radius-pill);
      }

      .empty-state {
        padding: 44px 24px;
        text-align: center;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 10px;
      }

      .empty-illustration {
        margin-bottom: 4px;
      }

      .empty-svg {
        width: 96px;
        height: 76px;
      }

      .svg-card-surface {
        fill: var(--bg-surface-muted);
        stroke: var(--border-strong);
      }

      .svg-accent-fill {
        fill: var(--accent-indigo);
      }

      .svg-muted-fill {
        fill: var(--border-strong);
      }

      .svg-badge-bg {
        fill: var(--accent-indigo-soft);
        stroke: var(--border-indigo);
      }

      .svg-badge-stroke {
        stroke: var(--accent-indigo);
      }

      .empty-heading {
        font-size: 15px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .empty-title {
        max-width: 440px;
        color: var(--ink-secondary);
        font-size: 13.5px;
        line-height: 1.5;
      }

      @media (prefers-reduced-motion: reduce) {
        .filter-pill,
        .deal-row,
        .search-clear-btn,
        .sort-reset-pill,
        .sort-header-btn,
        .quick-icon-btn,
        .quick-action-btn,
        .row-open-btn {
          transition: none;
        }
      }

      @media (max-width: 1020px) {
        .kpi-grid {
          grid-template-columns: repeat(2, minmax(0, 1fr));
        }

        .deal-table-head {
          display: none;
        }

        .deal-row {
          grid-template-columns: 1fr auto;
          gap: 10px 16px;
        }

        .deal-deposit {
          display: none;
        }

        .deal-actions {
          grid-column: 1 / -1;
          justify-content: flex-start;
        }
      }

      @media (max-width: 560px) {
        .kpi-grid {
          grid-template-columns: 1fr;
        }

        .currency-filter {
          flex: 1 1 100%;
        }
      }
    `,
  ],
})
export class PipelineBoardComponent {
  readonly proposals = input.required<Proposal[]>();
  readonly locale = input<Locale>('fr');
  readonly loading = input<boolean>(false);
  readonly busyProposalId = input<string | null>(null);

  readonly selectProposal = output<Proposal>();
  readonly newCall = output<void>();
  readonly sendProposalQuick = output<Proposal>();
  readonly duplicateProposal = output<Proposal>();
  readonly deleteProposal = output<Proposal>();
  readonly copyShareLink = output<Proposal>();

  readonly selectedStatus = signal<FilterStatus>('all');
  readonly selectedCurrency = signal<FilterCurrency>('all');
  readonly searchQuery = signal<string>('');
  readonly sortCriteria = signal<SortCriterion[]>([...DEFAULT_SORT_CRITERIA]);
  readonly pendingDeleteId = signal<string | null>(null);

  readonly statusFilters: FilterStatus[] = ['all', 'draft', 'sent', 'viewed', 'signed', 'paid'];
  readonly skeletonPlaceholders = [1, 2, 3, 4];

  readonly statusCounts = computed(() =>
    countProposalsByStatus(this.proposals(), this.selectedCurrency(), this.searchQuery())
  );

  readonly filteredProposals = computed(() =>
    filterProposals(this.proposals(), {
      status: this.selectedStatus(),
      currency: this.selectedCurrency(),
      query: this.searchQuery(),
    })
  );

  readonly sortedProposals = computed(() =>
    sortProposals(this.filteredProposals(), this.sortCriteria())
  );

  readonly hasCustomSort = computed(() => {
    const criteria = this.sortCriteria();
    return !(
      criteria.length === 1 &&
      criteria[0].column === 'created_at' &&
      criteria[0].direction === 'desc'
    );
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
      .reduce((sum, p) => sum + toEurEquivalent(p.total_amount, p.currency), 0)
  );

  readonly signedRevenueEur = computed(() =>
    this.proposals()
      .filter((p) => p.status === 'signed' || p.status === 'paid')
      .reduce((sum, p) => sum + toEurEquivalent(p.total_amount, p.currency), 0)
  );

  readonly depositsCollectedEur = computed(() =>
    this.proposals()
      .filter((p) => p.deposit_paid || p.status === 'paid')
      .reduce((sum, p) => sum + toEurEquivalent(p.deposit_amount, p.currency), 0)
  );

  readonly closingRate = computed(() => {
    const total = this.proposals().length;
    if (total === 0) {
      return 0;
    }
    return Math.round((this.signedCount() / total) * 100);
  });

  onSearchInput(event: Event): void {
    const inputEl = event.target as HTMLInputElement | null;
    this.searchQuery.set(inputEl?.value ?? '');
  }

  clearSearch(): void {
    this.searchQuery.set('');
  }

  onCurrencyChange(event: Event): void {
    const selectEl = event.target as HTMLSelectElement | null;
    const val = (selectEl?.value ?? 'all') as FilterCurrency;
    this.selectedCurrency.set(val === 'EUR' || val === 'USD' || val === 'XAF' ? val : 'all');
  }

  resetFilters(): void {
    this.selectedStatus.set('all');
    this.selectedCurrency.set('all');
    this.searchQuery.set('');
  }

  onHeaderSort(column: SortColumn, event: MouseEvent): void {
    const multiColumn = event.shiftKey;
    this.sortCriteria.update((current) => toggleSortCriterion(current, column, multiColumn));
  }

  resetSort(): void {
    this.sortCriteria.set([...DEFAULT_SORT_CRITERIA]);
  }

  sortIndicator(column: SortColumn): SortIndicator {
    return getSortIndicator(this.sortCriteria(), column);
  }

  ariaSortFor(column: SortColumn): 'ascending' | 'descending' | 'none' {
    const ind = this.sortIndicator(column);
    if (!ind.active || !ind.direction) {
      return 'none';
    }
    return ind.direction === 'asc' ? 'ascending' : 'descending';
  }

  sortHint(): string {
    return this.locale() === 'fr'
      ? 'Cliquer pour trier · Shift+Clic pour tri multi-colonnes'
      : 'Click to sort · Shift+Click for multi-column sort';
  }

  sortSummaryText(): string {
    const isFr = this.locale() === 'fr';
    const labels: Record<SortColumn, string> = isFr
      ? {
          reference: 'Réf.',
          client: 'Client',
          status: 'Statut',
          amount: 'Montant',
          deposit: 'Acompte',
          created_at: 'Date',
        }
      : {
          reference: 'Ref.',
          client: 'Client',
          status: 'Status',
          amount: 'Value',
          deposit: 'Deposit',
          created_at: 'Date',
        };
    const parts = this.sortCriteria().map(
      (c) => `${labels[c.column]} ${c.direction === 'asc' ? '↑' : '↓'}`
    );
    return `${isFr ? 'Tri' : 'Sort'}: ${parts.join(' · ')}`;
  }

  onQuickSend(event: Event, proposal: Proposal): void {
    event.stopPropagation();
    this.pendingDeleteId.set(null);
    this.sendProposalQuick.emit(proposal);
  }

  onQuickCopyLink(event: Event, proposal: Proposal): void {
    event.stopPropagation();
    this.pendingDeleteId.set(null);
    this.copyShareLink.emit(proposal);
  }

  onQuickDuplicate(event: Event, proposal: Proposal): void {
    event.stopPropagation();
    this.pendingDeleteId.set(null);
    this.duplicateProposal.emit(proposal);
  }

  onQuickOpen(event: Event, proposal: Proposal): void {
    event.stopPropagation();
    this.pendingDeleteId.set(null);
    this.selectProposal.emit(proposal);
  }

  requestDelete(event: Event, id: string): void {
    event.stopPropagation();
    this.pendingDeleteId.set(id);
  }

  cancelDelete(event: Event): void {
    event.stopPropagation();
    this.pendingDeleteId.set(null);
  }

  confirmDelete(event: Event, proposal: Proposal): void {
    event.stopPropagation();
    this.pendingDeleteId.set(null);
    this.deleteProposal.emit(proposal);
  }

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
    return this.statusCounts()[filter];
  }

  formatAmount(amount: number, currency: Proposal['currency']): string {
    return formatCurrency(amount, currency);
  }

  formatEur(amount: number): string {
    return formatCurrency(amount, 'EUR');
  }
}
