import { Injectable, OnDestroy, computed, signal } from '@angular/core';
import {
  MAX_VISIBLE_TOASTS,
  ToastItem,
  ToastOptions,
  createToastItem,
  enqueueToast,
  removeToast,
} from './toast.model';

export * from './toast.model';

interface ActiveToastTimer {
  handle: ReturnType<typeof setTimeout> | null;
  remainingMs: number;
  startedAt: number | null;
}

@Injectable({ providedIn: 'root' })
export class ToastStore implements OnDestroy {
  private readonly _toasts = signal<ToastItem[]>([]);
  private readonly timers = new Map<string, ActiveToastTimer>();

  readonly toasts = this._toasts.asReadonly();
  readonly hasToasts = computed(() => this._toasts().length > 0);
  readonly count = computed(() => this._toasts().length);

  show(options: ToastOptions): string {
    const item = createToastItem(options);
    this.clearTimer(item.id);

    const { next, evictedIds } = enqueueToast(this._toasts(), item, MAX_VISIBLE_TOASTS);
    for (const evictedId of evictedIds) {
      this.clearTimer(evictedId);
    }

    this._toasts.set(next);
    if (item.durationMs > 0) {
      this.startTimer(item.id, item.durationMs);
    }
    return item.id;
  }

  success(message: string, options?: Omit<ToastOptions, 'message' | 'variant'>): string {
    return this.show({ ...options, message, variant: 'success' });
  }

  info(message: string, options?: Omit<ToastOptions, 'message' | 'variant'>): string {
    return this.show({ ...options, message, variant: 'info' });
  }

  warning(message: string, options?: Omit<ToastOptions, 'message' | 'variant'>): string {
    return this.show({ ...options, message, variant: 'warning' });
  }

  error(message: string, options?: Omit<ToastOptions, 'message' | 'variant'>): string {
    return this.show({ ...options, message, variant: 'error' });
  }

  undo(
    message: string,
    undoLabel: string,
    onUndo: () => void | Promise<void>,
    options?: Omit<ToastOptions, 'message' | 'action'>
  ): string {
    return this.show({
      ...options,
      variant: options?.variant ?? 'info',
      message,
      action: {
        label: undoLabel,
        onClick: onUndo,
      },
    });
  }

  pauseTimer(id: string): void {
    const active = this.timers.get(id);
    if (!active || active.handle === null || active.startedAt === null) {
      return;
    }
    clearTimeout(active.handle);
    const elapsed = Math.max(0, Date.now() - active.startedAt);
    const remainingMs = Math.max(250, active.remainingMs - elapsed);
    this.timers.set(id, {
      handle: null,
      remainingMs,
      startedAt: null,
    });
  }

  resumeTimer(id: string): void {
    const active = this.timers.get(id);
    if (!active || active.handle !== null || active.remainingMs <= 0) {
      return;
    }
    this.startTimer(id, active.remainingMs);
  }

  async triggerAction(id: string): Promise<void> {
    const target = this._toasts().find((item) => item.id === id);
    if (!target?.action) {
      return;
    }
    this.dismiss(id);
    await target.action.onClick();
  }

  dismiss(id: string): void {
    this.clearTimer(id);
    this._toasts.update((current) => removeToast(current, id));
  }

  clear(): void {
    for (const id of this.timers.keys()) {
      this.clearTimer(id);
    }
    this._toasts.set([]);
  }

  ngOnDestroy(): void {
    this.clear();
  }

  private startTimer(id: string, durationMs: number): void {
    this.clearTimer(id);
    const handle = setTimeout(() => {
      this.dismiss(id);
    }, durationMs);
    this.timers.set(id, {
      handle,
      remainingMs: durationMs,
      startedAt: Date.now(),
    });
  }

  private clearTimer(id: string): void {
    const active = this.timers.get(id);
    if (active?.handle !== null && active?.handle !== undefined) {
      clearTimeout(active.handle);
    }
    this.timers.delete(id);
  }
}
