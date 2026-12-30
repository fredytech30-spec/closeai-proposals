export type ToastVariant = 'success' | 'info' | 'warning' | 'error';

export interface ToastAction {
  label: string;
  onClick: () => void | Promise<void>;
}

export interface ToastOptions {
  id?: string;
  title?: string;
  message: string;
  variant?: ToastVariant;
  durationMs?: number;
  action?: ToastAction;
  dismissible?: boolean;
}

export interface ToastItem {
  id: string;
  title: string | null;
  message: string;
  variant: ToastVariant;
  durationMs: number;
  action: ToastAction | null;
  dismissible: boolean;
  createdAt: number;
}

export const DEFAULT_TOAST_DURATION_MS = 4200;
export const ERROR_TOAST_DURATION_MS = 6500;
export const MAX_VISIBLE_TOASTS = 5;

let fallbackCounter = 0;

export function defaultToastIdFactory(): string {
  fallbackCounter += 1;
  return `toast-${Date.now()}-${fallbackCounter}`;
}

export function resolveToastDuration(variant: ToastVariant, durationMs?: number): number {
  if (typeof durationMs === 'number' && Number.isFinite(durationMs) && durationMs >= 0) {
    return Math.round(durationMs);
  }
  return variant === 'error' ? ERROR_TOAST_DURATION_MS : DEFAULT_TOAST_DURATION_MS;
}

export function createToastItem(
  options: ToastOptions,
  now: number = Date.now(),
  idFactory: () => string = defaultToastIdFactory
): ToastItem {
  const variant: ToastVariant = options.variant ?? 'info';
  const cleanId = options.id?.trim() || idFactory();
  const cleanTitle = options.title?.trim() || null;
  const cleanMessage = options.message.trim();

  return {
    id: cleanId,
    title: cleanTitle,
    message: cleanMessage,
    variant,
    durationMs: resolveToastDuration(variant, options.durationMs),
    action: options.action ?? null,
    dismissible: options.dismissible ?? true,
    createdAt: now,
  };
}

export function enqueueToast(
  queue: readonly ToastItem[],
  item: ToastItem,
  maxToasts: number = MAX_VISIBLE_TOASTS
): { next: ToastItem[]; evictedIds: string[] } {
  const cap = Math.max(1, Math.floor(maxToasts));
  const existingIndex = queue.findIndex((entry) => entry.id === item.id);

  if (existingIndex >= 0) {
    const next = queue.map((entry, idx) => (idx === existingIndex ? item : entry));
    return { next, evictedIds: [] };
  }

  const combined = [...queue, item];
  if (combined.length <= cap) {
    return { next: combined, evictedIds: [] };
  }

  const overflowCount = combined.length - cap;
  const evictedIds = combined.slice(0, overflowCount).map((entry) => entry.id);
  const next = combined.slice(overflowCount);
  return { next, evictedIds };
}

export function removeToast(queue: readonly ToastItem[], id: string): ToastItem[] {
  return queue.filter((entry) => entry.id !== id);
}
