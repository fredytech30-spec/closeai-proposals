import { Component, inject, input } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Locale } from '../../models/proposal.model';
import { ToastStore, ToastVariant } from '../core/store/toast.store';

@Component({
  selector: 'app-toast-container',
  standalone: true,
  imports: [CommonModule],
  template: `
    <section
      class="toast-region no-print"
      role="status"
      aria-live="polite"
      aria-atomic="false"
      [attr.aria-label]="locale() === 'fr' ? 'Notifications' : 'Notifications'"
    >
      @for (toast of toastStore.toasts(); track toast.id) {
        <article
          class="toast-card"
          [ngClass]="'toast-card--' + toast.variant"
          role="status"
          aria-live="polite"
          aria-atomic="true"
          (mouseenter)="toastStore.pauseTimer(toast.id)"
          (mouseleave)="toastStore.resumeTimer(toast.id)"
          (focusin)="toastStore.pauseTimer(toast.id)"
          (focusout)="toastStore.resumeTimer(toast.id)"
        >
          <span class="toast-accent" aria-hidden="true"></span>

          <div class="toast-icon-badge" aria-hidden="true">
            @switch (toast.variant) {
              @case ('success') {
                <svg viewBox="0 0 20 20" fill="none" class="toast-svg">
                  <path
                    d="M5 10.5L8.25 13.75L15 7"
                    stroke="currentColor"
                    stroke-width="2"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                </svg>
              }
              @case ('warning') {
                <svg viewBox="0 0 20 20" fill="none" class="toast-svg">
                  <path
                    d="M10 6.5V10.5M10 13.5H10.01M8.6 3.9L2.8 14.1C2.2 15.1 2.9 16.4 4.1 16.4H15.9C17.1 16.4 17.8 15.1 17.2 14.1L11.4 3.9C10.8 2.9 9.2 2.9 8.6 3.9Z"
                    stroke="currentColor"
                    stroke-width="1.75"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                </svg>
              }
              @case ('error') {
                <svg viewBox="0 0 20 20" fill="none" class="toast-svg">
                  <circle cx="10" cy="10" r="7" stroke="currentColor" stroke-width="1.75" />
                  <path
                    d="M10 6.75V10.25M10 13.25H10.01"
                    stroke="currentColor"
                    stroke-width="1.85"
                    stroke-linecap="round"
                  />
                </svg>
              }
              @default {
                <svg viewBox="0 0 20 20" fill="none" class="toast-svg">
                  <circle cx="10" cy="10" r="7" stroke="currentColor" stroke-width="1.75" />
                  <path
                    d="M10 9.25V13.25M10 6.75H10.01"
                    stroke="currentColor"
                    stroke-width="1.85"
                    stroke-linecap="round"
                  />
                </svg>
              }
            }
          </div>

          <div class="toast-body">
            @if (toast.title) {
              <div class="toast-title">{{ toast.title }}</div>
            }
            <p class="toast-message">{{ toast.message }}</p>
          </div>

          <div class="toast-actions">
            @if (toast.action; as action) {
              <button
                type="button"
                class="toast-action-btn"
                (click)="onActionClick(toast.id)"
              >
                {{ action.label }}
              </button>
            }

            @if (toast.dismissible) {
              <button
                type="button"
                class="toast-dismiss-btn"
                [attr.aria-label]="dismissAriaLabel(toast.variant)"
                (click)="toastStore.dismiss(toast.id)"
              >
                <svg viewBox="0 0 16 16" fill="none" class="toast-close-svg" aria-hidden="true">
                  <path
                    d="M4.5 4.5L11.5 11.5M11.5 4.5L4.5 11.5"
                    stroke="currentColor"
                    stroke-width="1.75"
                    stroke-linecap="round"
                  />
                </svg>
              </button>
            }
          </div>
        </article>
      }
    </section>
  `,
  styles: [
    `
      .toast-region {
        position: fixed;
        right: 20px;
        bottom: 20px;
        z-index: 60;
        display: flex;
        flex-direction: column;
        gap: 10px;
        width: min(400px, calc(100vw - 28px));
        pointer-events: none;
      }

      .toast-card {
        pointer-events: auto;
        position: relative;
        overflow: hidden;
        display: grid;
        grid-template-columns: auto 1fr auto;
        align-items: start;
        gap: 11px;
        padding: 12px 12px 12px 15px;
        background: var(--bg-surface);
        color: var(--ink-primary);
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-lg);
        box-shadow: var(--shadow-md);
        animation: toast-slide-in 160ms cubic-bezier(0.16, 1, 0.3, 1);
        transition: border-color 140ms ease, box-shadow 140ms ease;
      }

      .toast-card:hover {
        border-color: var(--border-strong);
      }

      .toast-accent {
        position: absolute;
        left: 0;
        top: 0;
        bottom: 0;
        width: 3px;
        background: var(--accent-indigo);
      }

      .toast-card--success .toast-accent {
        background: var(--accent-emerald);
      }

      .toast-card--warning .toast-accent {
        background: var(--accent-amber);
      }

      .toast-card--error .toast-accent {
        background: var(--accent-rose);
      }

      .toast-icon-badge {
        width: 24px;
        height: 24px;
        border-radius: var(--radius-sm);
        display: grid;
        place-items: center;
        flex-shrink: 0;
        margin-top: 1px;
        background: var(--accent-indigo-soft);
        color: var(--accent-indigo);
      }

      .toast-card--success .toast-icon-badge {
        background: var(--accent-emerald-soft);
        color: var(--accent-emerald);
      }

      .toast-card--warning .toast-icon-badge {
        background: var(--accent-amber-soft);
        color: var(--accent-amber);
      }

      .toast-card--error .toast-icon-badge {
        background: var(--accent-rose-soft);
        color: var(--accent-rose);
      }

      .toast-svg {
        width: 15px;
        height: 15px;
      }

      .toast-body {
        min-width: 0;
        display: flex;
        flex-direction: column;
        gap: 2px;
      }

      .toast-title {
        font-size: 13px;
        font-weight: 600;
        line-height: 1.35;
        color: var(--ink-primary);
      }

      .toast-message {
        font-size: 13px;
        line-height: 1.45;
        color: var(--ink-secondary);
        word-break: break-word;
      }

      .toast-actions {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        flex-shrink: 0;
      }

      .toast-action-btn {
        border: 1px solid var(--border-indigo);
        background: var(--accent-indigo-soft);
        color: var(--accent-indigo);
        border-radius: var(--radius-sm);
        padding: 4px 9px;
        font-size: 12px;
        font-weight: 600;
        line-height: 1.3;
        transition: background-color 140ms ease, border-color 140ms ease;
      }

      .toast-action-btn:hover {
        background: var(--bg-subtle);
        border-color: var(--accent-indigo);
      }

      .toast-action-btn:focus-visible,
      .toast-dismiss-btn:focus-visible {
        outline: 2px solid var(--accent-indigo);
        outline-offset: 2px;
      }

      .toast-dismiss-btn {
        width: 26px;
        height: 26px;
        border: 1px solid transparent;
        background: transparent;
        color: var(--ink-secondary);
        border-radius: var(--radius-sm);
        display: grid;
        place-items: center;
        transition: background-color 140ms ease, color 140ms ease;
      }

      .toast-dismiss-btn:hover {
        background: var(--bg-subtle);
        color: var(--ink-primary);
      }

      .toast-close-svg {
        width: 14px;
        height: 14px;
      }

      @keyframes toast-slide-in {
        from {
          opacity: 0;
          transform: translateY(8px);
        }
        to {
          opacity: 1;
          transform: translateY(0);
        }
      }

      @media (max-width: 600px) {
        .toast-region {
          right: 14px;
          left: 14px;
          bottom: 14px;
          width: auto;
        }
      }

      @media (prefers-reduced-motion: reduce) {
        .toast-card {
          animation: none;
          transition: none;
        }

        .toast-action-btn,
        .toast-dismiss-btn {
          transition: none;
        }
      }
    `,
  ],
})
export class ToastContainerComponent {
  readonly toastStore = inject(ToastStore);
  readonly locale = input<Locale>('fr');

  onActionClick(id: string): void {
    void this.toastStore.triggerAction(id);
  }

  dismissAriaLabel(variant: ToastVariant): string {
    if (this.locale() === 'fr') {
      return `Fermer la notification (${variant})`;
    }
    return `Dismiss ${variant} notification`;
  }
}
