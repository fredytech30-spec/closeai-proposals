import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import {
  DealStatus,
  GenerateProposalPayload,
  Locale,
  Proposal,
  SignProposalPayload,
} from './models/proposal.model';
import { ProposalService } from './services/proposal.service';
import { ToastStore } from './core/store/toast.store';
import { PipelineBoardComponent } from './components/pipeline-board.component';
import { CallStudioComponent } from './components/call-studio.component';
import { ProposalPortalComponent } from './components/proposal-portal.component';
import { ToastContainerComponent } from './shared/toast-container.component';

type ActiveView = 'pipeline' | 'studio' | 'portal';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [
    CommonModule,
    PipelineBoardComponent,
    CallStudioComponent,
    ProposalPortalComponent,
    ToastContainerComponent,
  ],
  template: `
    <div class="app-layout">
      <!-- Minimalist Editorial Navbar -->
      <header class="navbar no-print">
        <div class="navbar-inner">
          <div class="nav-left">
            <button
              type="button"
              class="brand-btn"
              (click)="activeView.set('pipeline')"
            >
              <span class="brand-badge">CA</span>
              <span class="brand-name">CloseAI</span>
            </button>

            <nav class="nav-links" aria-label="Main navigation">
              <button
                type="button"
                class="nav-link"
                [class.nav-link--active]="activeView() === 'pipeline'"
                (click)="activeView.set('pipeline')"
              >
                {{ locale() === 'fr' ? 'Pipeline' : 'Pipeline' }}
              </button>
              <button
                type="button"
                class="nav-link"
                [class.nav-link--active]="activeView() === 'studio'"
                (click)="activeView.set('studio')"
              >
                {{ locale() === 'fr' ? 'Nouvel Appel → Devis' : 'New Call → Proposal' }}
              </button>
            </nav>
          </div>

          <div class="nav-right">
            @if (proposalService.saveState() !== 'idle') {
              <div
                class="save-indicator"
                [class.save-indicator--saving]="proposalService.saveState() === 'saving'"
                [class.save-indicator--saved]="proposalService.saveState() === 'saved'"
                [class.save-indicator--error]="proposalService.saveState() === 'error'"
                role="status"
                aria-live="polite"
                aria-atomic="true"
              >
                <span class="save-dot" aria-hidden="true"></span>
                <span>{{ saveStateLabel() }}</span>
              </div>
            }

            <!-- Live Django REST API Indicator -->
            <div
              class="api-indicator"
              [class.api-indicator--online]="proposalService.backendConnected()"
              [title]="
                proposalService.backendConnected()
                  ? 'Connected to Django REST API (http://localhost:8000)'
                  : 'Django API offline — running seamless local fallback'
              "
            >
              <span class="api-dot"></span>
              <span class="font-mono">
                {{
                  proposalService.backendConnected()
                    ? 'Django API :8000'
                    : locale() === 'fr'
                      ? 'Mode Local'
                      : 'Local Mode'
                }}
              </span>
            </div>

            <!-- FR / EN Language Toggle -->
            <div class="lang-toggle" role="group" aria-label="Language">
              <button
                type="button"
                class="lang-btn"
                [class.lang-btn--active]="locale() === 'fr'"
                (click)="locale.set('fr')"
              >
                FR
              </button>
              <button
                type="button"
                class="lang-btn"
                [class.lang-btn--active]="locale() === 'en'"
                (click)="locale.set('en')"
              >
                EN
              </button>
            </div>
          </div>
        </div>
      </header>

      <!-- Main Workspace -->
      <main class="main-container">
        @if (activeView() === 'pipeline') {
          <app-pipeline-board
            [proposals]="proposalService.proposals()"
            [locale]="locale()"
            (selectProposal)="openProposal($event)"
            (newCall)="activeView.set('studio')"
          />
        } @else if (activeView() === 'studio') {
          <app-call-studio
            [locale]="locale()"
            [loading]="proposalService.loading()"
            (generate)="handleGenerate($event)"
            (cancel)="activeView.set('pipeline')"
          />
        } @else if (selectedProposal(); as current) {
          <app-proposal-portal
            [proposal]="current"
            [locale]="locale()"
            [loading]="proposalService.loading()"
            (back)="activeView.set('pipeline')"
            (signProposal)="handleSign(current.id, $event)"
            (payDepositEvent)="handlePayDeposit(current.id)"
            (statusChange)="handleStatusChange(current.id, $event)"
          />
        }
      </main>

      <app-toast-container [locale]="locale()" />
    </div>
  `,
  styles: [
    `
      .app-layout {
        min-height: 100vh;
        display: flex;
        flex-direction: column;
      }

      .navbar {
        position: sticky;
        top: 0;
        z-index: 30;
        background: var(--bg-navbar);
        backdrop-filter: blur(8px);
        border-bottom: 1px solid var(--border-hairline);
      }

      .navbar-inner {
        max-width: 1180px;
        margin: 0 auto;
        padding: 0 24px;
        height: 58px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
      }

      .nav-left,
      .nav-right {
        display: flex;
        align-items: center;
        gap: 16px;
      }

      .brand-btn {
        display: inline-flex;
        align-items: center;
        gap: 9px;
        border: none;
        background: transparent;
        padding: 0;
      }

      .brand-badge {
        width: 26px;
        height: 26px;
        border-radius: var(--radius-sm);
        background: var(--accent-indigo);
        color: var(--ink-on-accent);
        display: grid;
        place-items: center;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: -0.02em;
      }

      .brand-name {
        font-size: 15px;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: var(--ink-primary);
      }

      .nav-links {
        display: flex;
        align-items: center;
        gap: 4px;
        padding-left: 12px;
        border-left: 1px solid var(--border-hairline);
      }

      .nav-link {
        border: none;
        background: transparent;
        padding: 6px 11px;
        border-radius: var(--radius-sm);
        font-size: 13px;
        font-weight: 500;
        color: var(--ink-secondary);
        transition:
          background-color var(--motion-base) var(--ease-standard),
          color var(--motion-base) var(--ease-standard);
      }

      .nav-link:hover {
        background: var(--bg-subtle);
        color: var(--ink-primary);
      }

      .nav-link--active {
        background: var(--accent-indigo-soft);
        color: var(--accent-indigo);
      }

      .api-indicator {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: var(--radius-pill);
        border: 1px solid var(--border-hairline);
        background: var(--bg-surface-muted);
        font-size: 11.5px;
        color: var(--ink-muted);
      }

      .api-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: var(--accent-neutral-dot);
      }

      .api-indicator--online {
        border-color: var(--border-emerald);
        background: var(--accent-emerald-soft);
        color: var(--accent-emerald);
      }

      .api-indicator--online .api-dot {
        background: var(--accent-emerald);
      }

      .save-indicator {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 10px;
        border-radius: 999px;
        border: 1px solid var(--border-hairline);
        background: var(--bg-subtle);
        color: var(--ink-secondary);
        font-size: 11.5px;
        font-weight: 500;
        transition: background-color 160ms ease, border-color 160ms ease, color 160ms ease;
      }

      .save-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: var(--ink-muted);
      }

      .save-indicator--saving {
        border-color: var(--border-indigo);
        background: var(--accent-indigo-soft);
        color: var(--accent-indigo);
      }

      .save-indicator--saving .save-dot {
        background: var(--accent-indigo);
        animation: save-pulse 900ms ease-in-out infinite;
      }

      .save-indicator--saved {
        border-color: var(--border-emerald);
        background: var(--accent-emerald-soft);
        color: var(--accent-emerald);
      }

      .save-indicator--saved .save-dot {
        background: var(--accent-emerald);
      }

      .save-indicator--error {
        border-color: var(--border-rose);
        background: var(--accent-rose-soft);
        color: var(--accent-rose);
      }

      .save-indicator--error .save-dot {
        background: var(--accent-rose);
      }

      @keyframes save-pulse {
        0%,
        100% {
          opacity: 1;
        }
        50% {
          opacity: 0.4;
        }
      }

      @media (prefers-reduced-motion: reduce) {
        .save-indicator,
        .save-indicator--saving .save-dot {
          animation: none;
          transition: none;
        }
      }

      .lang-toggle {
        display: inline-flex;
        padding: 2px;
        background: var(--bg-subtle);
        border: 1px solid var(--border-hairline);
        border-radius: 6px;
      }

      .lang-btn {
        border: none;
        background: transparent;
        padding: 3px 8px;
        border-radius: 4px;
        font-size: 11.5px;
        font-weight: 600;
        color: var(--ink-muted);
      }

      .lang-btn--active {
        background: var(--bg-surface);
        color: var(--ink-primary);
        box-shadow: var(--shadow-xs);
      }

      .main-container {
        width: 100%;
        max-width: 1180px;
        margin: 0 auto;
        padding: 28px 24px 56px;
        flex: 1;
      }

      @media (max-width: 720px) {
        .navbar-inner {
          padding: 0 14px;
        }

        .api-indicator {
          display: none;
        }

        .main-container {
          padding: 20px 14px 40px;
        }
      }
    `,
  ],
})
export class AppComponent implements OnInit {
  readonly proposalService = inject(ProposalService);
  readonly toastStore = inject(ToastStore);

  readonly activeView = signal<ActiveView>('pipeline');
  readonly locale = signal<Locale>('fr');
  readonly selectedProposalId = this.proposalService.selectedId;
  readonly selectedProposal = this.proposalService.selectedProposal;

  readonly saveStateLabel = computed<string>(() => {
    const state = this.proposalService.saveState();
    const isFr = this.locale() === 'fr';
    switch (state) {
      case 'saving':
        return isFr ? 'Enregistrement…' : 'Saving…';
      case 'saved':
        return isFr ? 'Enregistré' : 'Saved';
      case 'error':
        return isFr ? 'Échec · Rollback' : 'Error · Rolled back';
      case 'idle':
      default:
        return '';
    }
  });

  ngOnInit(): void {
    void this.proposalService.fetchProposals();
  }

  openProposal(proposal: Proposal): void {
    this.proposalService.selectProposal(proposal.id);
    this.activeView.set('portal');
  }

  async handleGenerate(payload: GenerateProposalPayload): Promise<void> {
    try {
      const created = await this.proposalService.generateProposal(payload);
      this.proposalService.selectProposal(created.id);
      this.activeView.set('portal');
      this.toastStore.success(
        this.locale() === 'fr'
          ? `Proposition ${created.reference} générée.`
          : `Proposal ${created.reference} generated.`
      );
    } catch (err) {
      this.toastStore.error(this.extractErrorMessage(err));
    }
  }

  async handleSign(id: string, payload: SignProposalPayload): Promise<void> {
    try {
      const updated = await this.proposalService.signProposal(id, payload);
      this.toastStore.success(
        this.locale() === 'fr'
          ? `Signature enregistrée pour ${updated.reference}.`
          : `E-signature recorded for ${updated.reference}.`
      );
    } catch (err) {
      this.toastStore.error(this.extractErrorMessage(err));
    }
  }

  async handlePayDeposit(id: string): Promise<void> {
    try {
      const updated = await this.proposalService.payDeposit(id);
      this.toastStore.success(
        this.locale() === 'fr'
          ? `Acompte 30% encaissé pour ${updated.reference}.`
          : `30% deposit recorded for ${updated.reference}.`
      );
    } catch (err) {
      this.toastStore.error(this.extractErrorMessage(err));
    }
  }

  async handleStatusChange(id: string, status: DealStatus): Promise<void> {
    try {
      const updated = await this.proposalService.updateStatus(id, status);
      this.toastStore.info(
        this.locale() === 'fr'
          ? `Statut de ${updated.reference} mis à jour.`
          : `Status updated for ${updated.reference}.`
      );
    } catch (err) {
      this.toastStore.error(this.extractErrorMessage(err));
    }
  }

  private extractErrorMessage(err: unknown): string {
    if (err instanceof Error && err.message.trim()) {
      return err.message;
    }
    return this.locale() === 'fr'
      ? 'Une erreur est survenue lors de l’opération.'
      : 'An unexpected error occurred.';
  }
}
