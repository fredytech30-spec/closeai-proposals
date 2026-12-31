import { Component, OnDestroy, effect, input, output, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import {
  DealStatus,
  Locale,
  Proposal,
  SignProposalPayload,
  formatCurrency,
  getStatusLabel,
} from '../models/proposal.model';
import { PortalViewMode, buildClientShareUrl } from '../core/navigation/url-state';

@Component({
  selector: 'app-proposal-portal',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <div class="portal-shell">
      <!-- Top Action Toolbar (Hidden in Print) -->
      <div class="toolbar no-print">
        <div class="toolbar-left">
          <button type="button" class="btn btn-secondary" (click)="back.emit()">
            ← {{ locale() === 'fr' ? 'Pipeline' : 'Pipeline' }}
          </button>

          <div class="segmented" role="group" aria-label="View mode">
            <button
              type="button"
              class="segmented-btn"
              [class.segmented-btn--active]="viewMode() === 'agency'"
              [attr.aria-pressed]="viewMode() === 'agency'"
              (click)="setViewMode('agency')"
            >
              {{ locale() === 'fr' ? 'Vue Agence' : 'Agency View' }}
            </button>
            <button
              type="button"
              class="segmented-btn"
              [class.segmented-btn--active]="viewMode() === 'client'"
              [attr.aria-pressed]="viewMode() === 'client'"
              (click)="setViewMode('client')"
            >
              {{ locale() === 'fr' ? 'Portail Client' : 'Client Portal' }}
            </button>
          </div>
        </div>

        <div class="toolbar-right">
          @if (viewMode() === 'agency') {
            <button
              type="button"
              class="btn btn-secondary"
              (click)="copyPortalLink()"
            >
              {{
                copiedLink()
                  ? locale() === 'fr'
                    ? 'Lien copié ✓'
                    : 'Link copied ✓'
                  : locale() === 'fr'
                    ? 'Copier lien client'
                    : 'Copy client link'
              }}
            </button>
          }

          <button type="button" class="btn btn-primary" (click)="exportPdf()">
            {{ locale() === 'fr' ? 'Exporter PDF' : 'Export PDF' }}
          </button>
        </div>
      </div>

      <!-- Agency Status Strip -->
      @if (viewMode() === 'agency') {
        <div class="card agency-bar no-print">
          <div class="agency-bar-info">
            <span class="agency-tag">
              {{ locale() === 'fr' ? 'Contrôle interne agence' : 'Internal Agency Controls' }}
            </span>
            <span class="agency-meta">
              {{
                locale() === 'fr'
                  ? 'Basculez sur « Portail Client » pour prévisualiser la signature et l’encaissement.'
                  : 'Switch to Client Portal to test e-signature and 30% deposit checkout.'
              }}
            </span>
          </div>
          <div class="agency-bar-actions">
            @if (proposal().status === 'draft') {
              <button
                type="button"
                class="btn btn-secondary"
                (click)="statusChange.emit('sent')"
              >
                {{ locale() === 'fr' ? 'Marquer Envoyé' : 'Mark as Sent' }}
              </button>
            }
            @if (proposal().status === 'sent') {
              <button
                type="button"
                class="btn btn-secondary"
                (click)="statusChange.emit('viewed')"
              >
                {{ locale() === 'fr' ? 'Simuler Consultation' : 'Mark as Viewed' }}
              </button>
            }
          </div>
        </div>
      }

      <!-- Editorial Proposal Document -->
      <article class="card proposal-document">
        <!-- Document Header -->
        <header class="doc-header">
          <div class="doc-brand">
            <div class="brand-mark">CA</div>
            <div>
              <div class="agency-name">{{ proposal().agency_name }}</div>
              <div class="doc-ref font-mono">{{ proposal().reference }}</div>
            </div>
          </div>

          <div class="doc-status-block">
            <span class="status-pill" [ngClass]="'status-' + proposal().status">
              <span class="status-dot"></span>
              <span>{{ statusText(proposal().status) }}</span>
            </span>
            <div class="doc-dates tabular-nums">
              <span>
                {{ locale() === 'fr' ? 'Valide jusqu’au' : 'Valid until' }}
                {{ proposal().valid_until }}
              </span>
              <span>·</span>
              <span>
                {{ proposal().timeline_weeks }}
                {{ locale() === 'fr' ? 'semaines' : 'weeks' }}
              </span>
            </div>
          </div>
        </header>

        <!-- Title & Client Block -->
        <section class="doc-hero">
          <div class="doc-title-col">
            <div class="eyebrow">
              {{ locale() === 'fr' ? 'PROPOSITION COMMERCIALE' : 'COMMERCIAL PROPOSAL' }}
            </div>
            <h1 class="doc-title">{{ proposal().title }}</h1>
          </div>

          <div class="client-box">
            <div class="eyebrow">{{ locale() === 'fr' ? 'PRÉPARÉ POUR' : 'PREPARED FOR' }}</div>
            <div class="client-company">{{ proposal().client_company }}</div>
            <div class="client-contact">{{ proposal().client_name }}</div>
            @if (proposal().client_email) {
              <div class="client-email">{{ proposal().client_email }}</div>
            }
          </div>
        </section>

        <!-- Executive Summary -->
        <section class="doc-section">
          <h2 class="section-title">
            {{ locale() === 'fr' ? '01. Synthèse Exécutive' : '01. Executive Summary' }}
          </h2>
          <p class="summary-text">{{ proposal().executive_summary }}</p>

          <div class="two-col-lists">
            <div class="list-box">
              <h3 class="list-title">
                {{ locale() === 'fr' ? 'Enjeux identifiés' : 'Identified Pain Points' }}
              </h3>
              <ul class="clean-list">
                @for (point of proposal().pain_points; track $index) {
                  <li>{{ point }}</li>
                }
              </ul>
            </div>

            <div class="list-box">
              <h3 class="list-title">
                {{ locale() === 'fr' ? 'Livrables clés' : 'Key Deliverables' }}
              </h3>
              <ul class="clean-list clean-list--check">
                @for (deliv of proposal().deliverables; track $index) {
                  <li>{{ deliv }}</li>
                }
              </ul>
            </div>
          </div>
        </section>

        <!-- Itemized Pricing Table -->
        <section class="doc-section">
          <h2 class="section-title">
            {{ locale() === 'fr' ? '02. Chiffrage Détaillé' : '02. Itemized Investment' }}
          </h2>

          <div class="table-wrap">
            <table class="pricing-table">
              <thead>
                <tr>
                  <th>{{ locale() === 'fr' ? 'Lot & Périmètre' : 'Scope & Deliverable' }}</th>
                  <th class="num-col">{{ locale() === 'fr' ? 'Jours' : 'Days' }}</th>
                  <th class="num-col">{{ locale() === 'fr' ? 'TJM' : 'Daily Rate' }}</th>
                  <th class="num-col">{{ locale() === 'fr' ? 'Total HT' : 'Total' }}</th>
                </tr>
              </thead>
              <tbody>
                @for (item of proposal().line_items; track item.id) {
                  <tr>
                    <td>
                      <div class="item-title">{{ item.title }}</div>
                      @if (item.description) {
                        <div class="item-desc">{{ item.description }}</div>
                      }
                    </td>
                    <td class="num-col tabular-nums">{{ item.days }}</td>
                    <td class="num-col tabular-nums">
                      {{ formatAmount(item.daily_rate) }}
                    </td>
                    <td class="num-col tabular-nums item-total">
                      {{ formatAmount(item.total) }}
                    </td>
                  </tr>
                }
              </tbody>
              <tfoot>
                <tr class="summary-row">
                  <td colspan="3" class="num-col">
                    {{ locale() === 'fr' ? 'Sous-total HT' : 'Subtotal' }}
                  </td>
                  <td class="num-col tabular-nums">
                    {{ formatAmount(proposal().subtotal) }}
                  </td>
                </tr>
                <tr class="total-row">
                  <td colspan="3" class="num-col">
                    {{ locale() === 'fr' ? 'Investissement Total' : 'Total Investment' }}
                  </td>
                  <td class="num-col tabular-nums">
                    {{ formatAmount(proposal().total_amount) }}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>
        </section>

        <!-- 30 / 40 / 30 Milestones -->
        <section class="doc-section">
          <h2 class="section-title">
            {{
              locale() === 'fr'
                ? '03. Échéancier de Paiement (30 / 40 / 30)'
                : '03. Milestone Billing Schedule (30 / 40 / 30)'
            }}
          </h2>

          <div class="milestone-grid">
            @for (ms of proposal().milestones; track ms.id) {
              <div class="milestone-card" [class.milestone-card--paid]="ms.paid">
                <div class="milestone-top">
                  <span class="milestone-pct font-mono">{{ ms.percentage }}%</span>
                  <span
                    class="milestone-badge"
                    [class.milestone-badge--paid]="ms.paid"
                  >
                    {{
                      ms.paid
                        ? locale() === 'fr'
                          ? 'Encaissé'
                          : 'Paid'
                        : locale() === 'fr'
                          ? 'Planifié'
                          : 'Scheduled'
                    }}
                  </span>
                </div>
                <div class="milestone-label">{{ ms.label }}</div>
                <div class="milestone-amount tabular-nums">
                  {{ formatAmount(ms.amount) }}
                </div>
                <div class="milestone-trigger">{{ ms.due_trigger }}</div>
              </div>
            }
          </div>
        </section>

        <!-- Interactive E-Signature & 30% Deposit Closing Grid -->
        <section class="doc-section closing-grid">
          <!-- Client E-Signature Box -->
          <div class="closing-card">
            <div class="closing-header">
              <h3 class="closing-title">
                {{
                  locale() === 'fr'
                    ? 'Signature Électronique Client'
                    : 'Client E-Signature'
                }}
              </h3>
              @if (proposal().signed_by) {
                <span class="verified-tag">
                  ✓ {{ locale() === 'fr' ? 'Signé' : 'Signed' }}
                </span>
              }
            </div>

            @if (proposal().signed_by) {
              <div class="signed-certificate">
                <div class="sig-script">{{ proposal().signed_by }}</div>
                <div class="sig-meta">
                  <strong>{{ proposal().signed_by }}</strong>
                  @if (proposal().signed_role) {
                    <span>· {{ proposal().signed_role }}</span>
                  }
                </div>
                <div class="sig-timestamp font-mono">
                  {{ proposal().signed_at | date: 'yyyy-MM-dd HH:mm' }} UTC ·
                  {{ proposal().reference }}
                </div>
              </div>
            } @else {
              <form class="sign-form no-print" (ngSubmit)="sign()">
                <div class="field">
                  <label class="field-label" for="signerName">
                    {{ locale() === 'fr' ? 'Nom complet du signataire' : 'Full Legal Name' }}
                  </label>
                  <input
                    id="signerName"
                    name="signerName"
                    type="text"
                    class="input"
                    required
                    [ngModel]="signerName()"
                    (ngModelChange)="signerName.set($event)"
                  />
                </div>

                <div class="field">
                  <label class="field-label" for="signerRole">
                    {{ locale() === 'fr' ? 'Fonction / Titre' : 'Role / Title' }}
                  </label>
                  <input
                    id="signerRole"
                    name="signerRole"
                    type="text"
                    class="input"
                    [placeholder]="locale() === 'fr' ? 'Ex. Directeur Général / VP Product' : 'e.g. COO / VP Product'"
                    [ngModel]="signerRole()"
                    (ngModelChange)="signerRole.set($event)"
                  />
                </div>

                <label class="checkbox-row">
                  <input
                    type="checkbox"
                    name="acceptedTerms"
                    [ngModel]="acceptedTerms()"
                    (ngModelChange)="acceptedTerms.set($event)"
                  />
                  <span>
                    {{
                      locale() === 'fr'
                        ? 'Bon pour accord : j’accepte le périmètre, les montants et l’échéancier 30/40/30.'
                        : 'I accept the scope, investment terms, and 30/40/30 billing schedule.'
                    }}
                  </span>
                </label>

                <button
                  type="submit"
                  class="btn btn-primary full-width"
                  [disabled]="!signerName().trim() || !acceptedTerms() || loading()"
                >
                  {{
                    locale() === 'fr'
                      ? 'Signer électroniquement'
                      : 'Sign Proposal Electronically'
                  }}
                </button>
              </form>
            }
          </div>

          <!-- 30% Deposit Payment Box -->
          <div class="closing-card">
            <div class="closing-header">
              <h3 class="closing-title">
                {{
                  locale() === 'fr'
                    ? 'Acompte de Lancement (30%)'
                    : 'Kickoff Deposit (30%)'
                }}
              </h3>
              @if (proposal().deposit_paid) {
                <span class="verified-tag">
                  ✓ {{ locale() === 'fr' ? 'Encaissé' : 'Paid' }}
                </span>
              }
            </div>

            <div class="deposit-amount-display tabular-nums">
              {{ formatAmount(proposal().deposit_amount) }}
            </div>

            @if (proposal().deposit_paid) {
              <div class="paid-banner">
                <div class="paid-banner-title">
                  {{
                    locale() === 'fr'
                      ? 'Acompte 30% réglé — Projet verrouillé au planning'
                      : '30% Deposit Paid — Kickoff Slot Reserved'
                  }}
                </div>
                <div class="sig-timestamp font-mono">
                  {{ proposal().deposit_paid_at | date: 'yyyy-MM-dd HH:mm' }} UTC · STRIPE-OK
                </div>
              </div>
            } @else {
              <p class="deposit-note">
                {{
                  locale() === 'fr'
                    ? 'Le règlement de l’acompte de 30% réserve immédiatement votre créneau de démarrage et déclenche le kickoff.'
                    : 'Paying the 30% kickoff deposit reserves your engineering slot and triggers project onboarding.'
                }}
              </p>

              <button
                type="button"
                class="btn btn-emerald full-width no-print"
                [disabled]="loading()"
                (click)="payDeposit()"
              >
                {{
                  locale() === 'fr'
                    ? 'Payer l’acompte 30% (' + formatAmount(proposal().deposit_amount) + ')'
                    : 'Pay 30% Deposit (' + formatAmount(proposal().deposit_amount) + ')'
                }}
              </button>
            }
          </div>
        </section>
      </article>
    </div>
  `,
  styles: [
    `
      .portal-shell {
        display: flex;
        flex-direction: column;
        gap: 16px;
      }

      .toolbar {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        flex-wrap: wrap;
      }

      .toolbar-left,
      .toolbar-right {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
      }

      .segmented {
        display: inline-flex;
        padding: 3px;
        background: var(--bg-subtle);
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-md);
      }

      .segmented-btn {
        border: none;
        background: transparent;
        padding: 5px 12px;
        border-radius: var(--radius-sm);
        font-size: 12.5px;
        font-weight: 500;
        color: var(--ink-secondary);
        transition:
          background-color var(--motion-base) var(--ease-standard),
          color var(--motion-base) var(--ease-standard),
          box-shadow var(--motion-base) var(--ease-standard);
      }

      .segmented-btn--active {
        background: var(--bg-surface);
        color: var(--ink-primary);
        box-shadow: var(--shadow-xs);
      }

      @media (prefers-reduced-motion: reduce) {
        .segmented-btn {
          transition: none;
        }
      }

      .agency-bar {
        padding: 12px 16px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        flex-wrap: wrap;
        background: var(--accent-indigo-tint);
        border-color: var(--border-indigo-soft);
      }

      .agency-bar-info {
        display: flex;
        align-items: center;
        gap: 10px;
        flex-wrap: wrap;
      }

      .agency-tag {
        font-size: 11.5px;
        font-weight: 600;
        color: var(--accent-indigo);
        background: var(--accent-indigo-soft);
        padding: 3px 8px;
        border-radius: 999px;
      }

      .agency-meta {
        font-size: 12.5px;
        color: var(--ink-secondary);
      }

      .agency-bar-actions {
        display: flex;
        gap: 8px;
      }

      /* Editorial Document Surface */
      .proposal-document {
        max-width: 920px;
        width: 100%;
        margin: 0 auto;
        padding: 36px 40px;
        display: flex;
        flex-direction: column;
        gap: 28px;
      }

      .doc-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        padding-bottom: 20px;
        border-bottom: 1px solid var(--border-hairline);
        flex-wrap: wrap;
      }

      .doc-brand {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .brand-mark {
        width: 34px;
        height: 34px;
        border-radius: var(--radius-md);
        background: var(--accent-indigo);
        color: var(--ink-on-accent);
        display: grid;
        place-items: center;
        font-weight: 700;
        font-size: 12.5px;
        letter-spacing: -0.02em;
      }

      .agency-name {
        font-size: 14px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .doc-ref {
        font-size: 12px;
        color: var(--ink-muted);
      }

      .doc-status-block {
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 6px;
      }

      .doc-dates {
        display: flex;
        gap: 6px;
        font-size: 12px;
        color: var(--ink-muted);
      }

      .doc-hero {
        display: grid;
        grid-template-columns: minmax(0, 1.8fr) minmax(220px, 1fr);
        gap: 24px;
        align-items: start;
      }

      .eyebrow {
        font-size: 11px;
        font-weight: 600;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        color: var(--ink-muted);
        margin-bottom: 6px;
      }

      .doc-title {
        font-size: 24px;
        font-weight: 600;
        letter-spacing: -0.025em;
        line-height: 1.25;
        color: var(--ink-primary);
      }

      .client-box {
        padding: 14px 16px;
        background: var(--bg-surface-muted);
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-md);
      }

      .client-company {
        font-size: 14px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .client-contact {
        font-size: 13px;
        color: var(--ink-secondary);
        margin-top: 2px;
      }

      .client-email {
        font-size: 12px;
        color: var(--ink-muted);
        margin-top: 2px;
      }

      .doc-section {
        display: flex;
        flex-direction: column;
        gap: 14px;
      }

      .section-title {
        font-size: 14px;
        font-weight: 600;
        color: var(--ink-primary);
        padding-bottom: 8px;
        border-bottom: 1px solid var(--border-hairline);
      }

      .summary-text {
        font-size: 14px;
        line-height: 1.65;
        color: var(--ink-secondary);
      }

      .two-col-lists {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 16px;
      }

      .list-box {
        padding: 16px;
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-md);
        background: var(--bg-surface-soft);
      }

      .list-title {
        font-size: 12.5px;
        font-weight: 600;
        color: var(--ink-primary);
        margin-bottom: 10px;
      }

      .clean-list {
        margin: 0;
        padding-left: 18px;
        display: flex;
        flex-direction: column;
        gap: 6px;
        font-size: 13px;
        color: var(--ink-secondary);
      }

      .clean-list--check {
        list-style: none;
        padding-left: 0;
      }

      .clean-list--check li::before {
        content: '✓ ';
        color: var(--accent-emerald);
        font-weight: 600;
        margin-right: 4px;
      }

      /* Pricing Table */
      .table-wrap {
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-md);
        overflow-x: auto;
      }

      .pricing-table {
        width: 100%;
        border-collapse: collapse;
        font-size: 13px;
      }

      .pricing-table th {
        text-align: left;
        padding: 10px 14px;
        background: var(--bg-surface-muted);
        border-bottom: 1px solid var(--border-hairline);
        font-size: 11.5px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: var(--ink-muted);
      }

      .pricing-table td {
        padding: 13px 14px;
        border-bottom: 1px solid var(--border-hairline);
        vertical-align: top;
      }

      .pricing-table tbody tr:last-child td {
        border-bottom: 1px solid var(--border-strong);
      }

      .num-col {
        text-align: right;
        white-space: nowrap;
      }

      .item-title {
        font-weight: 500;
        color: var(--ink-primary);
      }

      .item-desc {
        margin-top: 3px;
        font-size: 12px;
        color: var(--ink-muted);
      }

      .item-total {
        font-weight: 600;
        color: var(--ink-primary);
      }

      .summary-row td {
        padding: 10px 14px;
        color: var(--ink-secondary);
        border-bottom: 1px solid var(--border-hairline);
      }

      .total-row td {
        padding: 13px 14px;
        background: var(--bg-surface-muted);
        font-size: 15px;
        font-weight: 700;
        color: var(--ink-primary);
        border-bottom: none;
      }

      /* Milestones */
      .milestone-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
      }

      .milestone-card {
        padding: 16px;
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-md);
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .milestone-card--paid {
        border-color: var(--border-emerald);
        background: var(--accent-emerald-soft);
      }

      .milestone-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
      }

      .milestone-pct {
        font-size: 12px;
        font-weight: 600;
        color: var(--accent-indigo);
      }

      .milestone-badge {
        font-size: 11px;
        font-weight: 500;
        padding: 2px 7px;
        border-radius: 999px;
        background: var(--bg-subtle);
        color: var(--ink-secondary);
      }

      .milestone-badge--paid {
        background: var(--accent-emerald);
        color: var(--ink-on-accent);
      }

      .milestone-label {
        font-size: 13px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .milestone-amount {
        font-size: 18px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .milestone-trigger {
        font-size: 12px;
        color: var(--ink-secondary);
      }

      /* Closing Grid */
      .closing-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 16px;
        padding-top: 8px;
      }

      .closing-card {
        padding: 20px;
        border: 1px solid var(--border-hairline);
        border-radius: var(--radius-md);
        display: flex;
        flex-direction: column;
        gap: 12px;
        background: var(--bg-surface-soft);
      }

      .closing-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }

      .closing-title {
        font-size: 14px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .verified-tag {
        font-size: 11.5px;
        font-weight: 600;
        color: var(--accent-emerald);
        background: var(--accent-emerald-soft);
        border: 1px solid var(--border-emerald);
        padding: 2px 8px;
        border-radius: var(--radius-pill);
      }

      .sign-form {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }

      .field {
        display: flex;
        flex-direction: column;
        gap: 5px;
      }

      .field-label {
        font-size: 12px;
        font-weight: 500;
        color: var(--ink-secondary);
      }

      .checkbox-row {
        display: flex;
        align-items: flex-start;
        gap: 8px;
        font-size: 12px;
        color: var(--ink-secondary);
        cursor: pointer;
      }

      .checkbox-row input {
        margin-top: 2px;
      }

      .full-width {
        width: 100%;
        padding: 10px 14px;
      }

      .signed-certificate {
        padding: 16px;
        background: var(--accent-emerald-soft);
        border: 1px solid var(--border-emerald);
        border-radius: var(--radius-md);
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .sig-script {
        font-family: var(--font-serif-sig);
        font-style: italic;
        font-size: 22px;
        color: var(--accent-emerald);
      }

      .sig-meta {
        font-size: 12.5px;
        color: var(--ink-primary);
      }

      .sig-timestamp {
        font-size: 11px;
        color: var(--ink-muted);
      }

      .deposit-amount-display {
        font-size: 26px;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: var(--ink-primary);
      }

      .deposit-note {
        font-size: 12.5px;
        color: var(--ink-secondary);
        line-height: 1.5;
      }

      .paid-banner {
        padding: 14px;
        background: var(--accent-emerald-soft);
        border: 1px solid var(--border-emerald);
        border-radius: var(--radius-md);
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .paid-banner-title {
        font-size: 13px;
        font-weight: 600;
        color: var(--accent-emerald);
      }

      @media (max-width: 780px) {
        .proposal-document {
          padding: 22px 18px;
        }

        .doc-hero,
        .two-col-lists,
        .milestone-grid,
        .closing-grid {
          grid-template-columns: 1fr;
        }

        .doc-status-block {
          align-items: flex-start;
        }
      }
    `,
  ],
})
export class ProposalPortalComponent implements OnDestroy {
  readonly proposal = input.required<Proposal>();
  readonly locale = input<Locale>('fr');
  readonly loading = input<boolean>(false);
  readonly portalMode = input<PortalViewMode>('client');

  readonly back = output<void>();
  readonly portalModeChange = output<PortalViewMode>();
  readonly signProposal = output<SignProposalPayload>();
  readonly payDepositEvent = output<void>();
  readonly statusChange = output<DealStatus>();

  readonly viewMode = signal<PortalViewMode>('client');
  readonly signerName = signal<string>('');
  readonly signerRole = signal<string>('');
  readonly acceptedTerms = signal<boolean>(true);
  readonly copiedLink = signal<boolean>(false);
  private copiedTimer: ReturnType<typeof setTimeout> | null = null;

  constructor() {
    effect(() => {
      this.viewMode.set(this.portalMode());
    });
    effect(() => {
      const current = this.proposal();
      this.signerName.set(current.signed_by ?? current.client_name);
      this.signerRole.set(current.signed_role ?? '');
    });
  }

  ngOnDestroy(): void {
    if (this.copiedTimer !== null) {
      clearTimeout(this.copiedTimer);
      this.copiedTimer = null;
    }
  }

  setViewMode(mode: PortalViewMode): void {
    this.viewMode.set(mode);
    this.portalModeChange.emit(mode);
  }

  sign(): void {
    const name = this.signerName().trim();
    if (!name || !this.acceptedTerms() || this.loading()) {
      return;
    }
    this.signProposal.emit({
      signerName: name,
      signed_by: name,
      signed_role: this.signerRole().trim(),
    });
  }

  payDeposit(): void {
    if (this.loading() || this.proposal().deposit_paid) {
      return;
    }
    this.payDepositEvent.emit();
  }

  exportPdf(): void {
    window.print();
  }

  copyPortalLink(): void {
    const shareUrl = buildClientShareUrl(
      window.location.origin,
      window.location.pathname,
      this.proposal().id
    );
    if (navigator.clipboard) {
      navigator.clipboard.writeText(shareUrl).catch(() => undefined);
    }
    this.copiedLink.set(true);
    if (this.copiedTimer !== null) {
      clearTimeout(this.copiedTimer);
    }
    this.copiedTimer = setTimeout(() => {
      this.copiedLink.set(false);
      this.copiedTimer = null;
    }, 2000);
  }

  formatAmount(amount: number): string {
    return formatCurrency(amount, this.proposal().currency);
  }

  statusText(status: DealStatus): string {
    return getStatusLabel(status, this.locale());
  }
}
