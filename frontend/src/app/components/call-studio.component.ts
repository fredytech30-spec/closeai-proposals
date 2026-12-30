import { Component, computed, input, output, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import {
  Currency,
  GenerateProposalPayload,
  Locale,
  SAMPLE_CALL_NOTES,
  SampleCallPreset,
} from '../models/proposal.model';

@Component({
  selector: 'app-call-studio',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
    <div class="studio">
      <header class="studio-header">
        <div>
          <h1 class="page-title">
            {{
              locale() === 'fr'
                ? 'Studio Appel → Proposition'
                : 'Call-to-Proposal Studio'
            }}
          </h1>
          <p class="page-subtitle">
            {{
              locale() === 'fr'
                ? 'Collez vos notes d’appel découverte. CloseAI génère le chiffrage détaillé, les jalons 30/40/30 et le portail de signature.'
                : 'Paste your discovery call transcript. CloseAI structures itemized pricing, 30/40/30 milestones, and a client e-sign portal.'
            }}
          </p>
        </div>
        <button type="button" class="btn btn-secondary" (click)="cancel.emit()">
          ← {{ locale() === 'fr' ? 'Retour Pipeline' : 'Back to Pipeline' }}
        </button>
      </header>

      <!-- 3 One-Click Presets -->
      <section class="presets-section">
        <div class="section-eyebrow">
          {{
            locale() === 'fr'
              ? 'Exemples de transcriptions (1 clic)'
              : 'One-click discovery call presets'
          }}
        </div>
        <div class="preset-grid">
          @for (preset of presets; track preset.id) {
            <button
              type="button"
              class="card preset-card"
              [class.preset-card--active]="activePresetId() === preset.id"
              (click)="applyPreset(preset)"
            >
              <div class="preset-top">
                <span class="preset-label">{{ preset.label }}</span>
                <span class="preset-tag font-mono">{{ preset.tag }}</span>
              </div>
              <div class="preset-meta">
                {{ preset.client_company }} · {{ preset.client_name }}
              </div>
            </button>
          }
        </div>
      </section>

      <!-- Main Studio Grid -->
      <div class="studio-grid">
        <form class="card form-card" (ngSubmit)="submitForm()">
          <div class="form-row-3">
            <div class="field">
              <label class="field-label" for="clientName">
                {{ locale() === 'fr' ? 'Interlocuteur client' : 'Client Contact' }}
              </label>
              <input
                id="clientName"
                name="clientName"
                type="text"
                class="input"
                required
                [placeholder]="locale() === 'fr' ? 'Ex. Claire Delacroix' : 'e.g. Claire Delacroix'"
                [ngModel]="clientName()"
                (ngModelChange)="clientName.set($event)"
              />
            </div>

            <div class="field">
              <label class="field-label" for="clientCompany">
                {{ locale() === 'fr' ? 'Entreprise' : 'Company' }}
              </label>
              <input
                id="clientCompany"
                name="clientCompany"
                type="text"
                class="input"
                required
                [placeholder]="locale() === 'fr' ? 'Ex. KronoPay SAS' : 'e.g. KronoPay SAS'"
                [ngModel]="clientCompany()"
                (ngModelChange)="clientCompany.set($event)"
              />
            </div>

            <div class="field">
              <label class="field-label" for="currency">
                {{ locale() === 'fr' ? 'Devise' : 'Currency' }}
              </label>
              <select
                id="currency"
                name="currency"
                class="select"
                [ngModel]="currency()"
                (ngModelChange)="currency.set($event)"
              >
                <option value="EUR">EUR (€)</option>
                <option value="USD">USD ($)</option>
                <option value="XAF">XAF (FCFA)</option>
                <option value="XOF">XOF (FCFA)</option>
              </select>
            </div>
          </div>

          <div class="field">
            <label class="field-label" for="clientEmail">
              {{ locale() === 'fr' ? 'Email du signataire (optionnel)' : 'Signatory Email (optional)' }}
            </label>
            <input
              id="clientEmail"
              name="clientEmail"
              type="email"
              class="input"
              placeholder="client@company.com"
              [ngModel]="clientEmail()"
              (ngModelChange)="clientEmail.set($event)"
            />
          </div>

          <div class="field">
            <div class="field-label-row">
              <label class="field-label" for="callNotes">
                {{
                  locale() === 'fr'
                    ? 'Transcription ou notes brutes d’appel'
                    : 'Raw Discovery Call Transcript / Notes'
                }}
              </label>
              <span class="word-count tabular-nums">
                {{ wordCount() }} {{ locale() === 'fr' ? 'mots' : 'words' }}
              </span>
            </div>
            <textarea
              id="callNotes"
              name="callNotes"
              class="textarea"
              required
              rows="8"
              [placeholder]="
                locale() === 'fr'
                  ? 'Collez ici vos notes Notion, transcript Meet/Zoom, objectifs business, délais et budget évoqués...'
                  : 'Paste your Notion notes, Zoom/Meet transcript, client pain points, timeline, and budget range...'
              "
              [ngModel]="callNotes()"
              (ngModelChange)="callNotes.set($event)"
            ></textarea>
          </div>

          <div class="form-footer">
            <span class="form-hint">
              {{
                locale() === 'fr'
                  ? 'Structure automatique : Synthèse · Postes chiffrés · Jalons 30/40/30 · Signature'
                  : 'Auto-structured: Executive Summary · Itemized Scope · 30/40/30 Milestones · E-Sign'
              }}
            </span>
            <button
              type="submit"
              class="btn btn-primary btn-generate"
              [disabled]="!canSubmit() || loading()"
            >
              @if (loading()) {
                <span>
                  {{
                    locale() === 'fr'
                      ? 'Structuration en cours...'
                      : 'Generating proposal...'
                  }}
                </span>
              } @else {
                <span>
                  {{
                    locale() === 'fr'
                      ? 'Générer la proposition (30s)'
                      : 'Generate Proposal (30s)'
                  }}
                </span>
              }
            </button>
          </div>
        </form>

        <!-- Editorial Output Specification Panel -->
        <aside class="card spec-panel">
          <div class="spec-title">
            {{
              locale() === 'fr'
                ? 'Pipeline de génération CloseAI'
                : 'CloseAI Generation Pipeline'
            }}
          </div>
          <ol class="spec-steps">
            <li>
              <span class="step-num font-mono">01</span>
              <div>
                <div class="step-heading">
                  {{ locale() === 'fr' ? 'Extraction enjeux & livrables' : 'Pain Points & Scope Extraction' }}
                </div>
                <p class="step-desc">
                  {{
                    locale() === 'fr'
                      ? 'Identifie les frictions métier et reformule une synthèse orientée ROI.'
                      : 'Extracts client bottlenecks and drafts an executive ROI summary.'
                  }}
                </p>
              </div>
            </li>
            <li>
              <span class="step-num font-mono">02</span>
              <div>
                <div class="step-heading">
                  {{ locale() === 'fr' ? 'Chiffrage & Échéancier 30/40/30' : 'Itemized Pricing & 30/40/30 Billing' }}
                </div>
                <p class="step-desc">
                  {{
                    locale() === 'fr'
                      ? 'Ventile les jours/TJM par lot et calcule automatiquement l’acompte 30%.'
                      : 'Breaks down days & daily rates with automated 30% kickoff deposit.'
                  }}
                </p>
              </div>
            </li>
            <li>
              <span class="step-num font-mono">03</span>
              <div>
                <div class="step-heading">
                  {{ locale() === 'fr' ? 'Portail Client E-Sign + PDF' : 'Client E-Sign Portal + PDF' }}
                </div>
                <p class="step-desc">
                  {{
                    locale() === 'fr'
                      ? 'Prêt à être signé en ligne et encaissé immédiatement par le client.'
                      : 'Ready for instant client e-signature, deposit payment, and PDF print.'
                  }}
                </p>
              </div>
            </li>
          </ol>
        </aside>
      </div>
    </div>
  `,
  styles: [
    `
      .studio {
        display: flex;
        flex-direction: column;
        gap: 20px;
      }

      .studio-header {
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
      }

      .page-subtitle {
        margin-top: 4px;
        font-size: 13.5px;
        color: var(--ink-secondary);
      }

      .section-eyebrow {
        font-size: 11.5px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: var(--ink-muted);
        margin-bottom: 10px;
      }

      .preset-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 12px;
      }

      .preset-card {
        padding: 14px 16px;
        text-align: left;
        display: flex;
        flex-direction: column;
        gap: 6px;
        transition:
          border-color var(--motion-base) var(--ease-standard),
          background-color var(--motion-base) var(--ease-standard);
      }

      .preset-card:hover {
        border-color: var(--accent-indigo);
        background: var(--accent-indigo-tint);
      }

      .preset-card--active {
        border-color: var(--accent-indigo);
        background: var(--accent-indigo-soft);
      }

      .preset-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }

      .preset-label {
        font-size: 13px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .preset-tag {
        font-size: 11px;
        color: var(--accent-indigo);
        background: var(--bg-surface);
        border: 1px solid var(--border-indigo);
        padding: 2px 6px;
        border-radius: var(--radius-xs);
        flex-shrink: 0;
      }

      @media (prefers-reduced-motion: reduce) {
        .preset-card {
          transition: none;
        }
      }

      .preset-meta {
        font-size: 12px;
        color: var(--ink-secondary);
      }

      .studio-grid {
        display: grid;
        grid-template-columns: minmax(0, 2fr) minmax(260px, 1fr);
        gap: 16px;
        align-items: start;
      }

      .form-card {
        padding: 22px;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }

      .form-row-3 {
        display: grid;
        grid-template-columns: 1fr 1fr 140px;
        gap: 12px;
      }

      .field {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .field-label-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
      }

      .field-label {
        font-size: 12.5px;
        font-weight: 500;
        color: var(--ink-primary);
      }

      .word-count {
        font-size: 11.5px;
        color: var(--ink-muted);
      }

      .form-footer {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        padding-top: 8px;
        border-top: 1px solid var(--border-hairline);
        flex-wrap: wrap;
      }

      .form-hint {
        font-size: 12px;
        color: var(--ink-muted);
      }

      .btn-generate {
        padding: 10px 18px;
        font-size: 13.5px;
      }

      .spec-panel {
        padding: 20px;
      }

      .spec-title {
        font-size: 13px;
        font-weight: 600;
        color: var(--ink-primary);
        padding-bottom: 12px;
        border-bottom: 1px solid var(--border-hairline);
      }

      .spec-steps {
        list-style: none;
        margin: 16px 0 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 16px;
      }

      .spec-steps li {
        display: flex;
        gap: 12px;
        align-items: flex-start;
      }

      .step-num {
        font-size: 11px;
        font-weight: 600;
        color: var(--accent-indigo);
        background: var(--accent-indigo-soft);
        padding: 3px 6px;
        border-radius: 4px;
        flex-shrink: 0;
      }

      .step-heading {
        font-size: 13px;
        font-weight: 600;
        color: var(--ink-primary);
      }

      .step-desc {
        margin-top: 2px;
        font-size: 12.5px;
        color: var(--ink-secondary);
        line-height: 1.45;
      }

      @media (max-width: 900px) {
        .preset-grid,
        .studio-grid,
        .form-row-3 {
          grid-template-columns: 1fr;
        }
      }
    `,
  ],
})
export class CallStudioComponent {
  readonly locale = input<Locale>('fr');
  readonly loading = input<boolean>(false);

  readonly generate = output<GenerateProposalPayload>();
  readonly cancel = output<void>();

  readonly presets = SAMPLE_CALL_NOTES;
  readonly activePresetId = signal<string | null>(null);

  readonly clientName = signal<string>('');
  readonly clientCompany = signal<string>('');
  readonly clientEmail = signal<string>('');
  readonly currency = signal<Currency>('EUR');
  readonly callNotes = signal<string>('');

  readonly wordCount = computed(() => {
    const text = this.callNotes().trim();
    if (!text) {
      return 0;
    }
    return text.split(/\s+/).length;
  });

  readonly canSubmit = computed(
    () =>
      this.clientName().trim().length > 1 &&
      this.clientCompany().trim().length > 1 &&
      this.callNotes().trim().length >= 20
  );

  applyPreset(preset: SampleCallPreset): void {
    this.activePresetId.set(preset.id);
    this.clientName.set(preset.client_name);
    this.clientCompany.set(preset.client_company);
    this.clientEmail.set(preset.client_email);
    this.currency.set(preset.currency);
    this.callNotes.set(preset.call_notes);
  }

  submitForm(): void {
    if (!this.canSubmit() || this.loading()) {
      return;
    }
    const notes = this.callNotes().trim();
    const lang = this.locale();
    this.generate.emit({
      client_name: this.clientName().trim(),
      client_company: this.clientCompany().trim(),
      client_email: this.clientEmail().trim(),
      currency: this.currency(),
      notes,
      lang,
      call_notes: notes,
      language: lang,
    });
  }
}
