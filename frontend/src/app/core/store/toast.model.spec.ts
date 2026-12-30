import assert from 'node:assert/strict';
import test from 'node:test';
import {
  DEFAULT_TOAST_DURATION_MS,
  ERROR_TOAST_DURATION_MS,
  MAX_VISIBLE_TOASTS,
  type ToastItem,
  createToastItem,
  enqueueToast,
  removeToast,
  resolveToastDuration,
} from './toast.model.ts';

test('resolveToastDuration applies variant defaults and honors sticky duration 0', () => {
  assert.equal(resolveToastDuration('success'), DEFAULT_TOAST_DURATION_MS);
  assert.equal(resolveToastDuration('info'), DEFAULT_TOAST_DURATION_MS);
  assert.equal(resolveToastDuration('warning'), DEFAULT_TOAST_DURATION_MS);
  assert.equal(resolveToastDuration('error'), ERROR_TOAST_DURATION_MS);
  assert.equal(resolveToastDuration('error', 0), 0);
  assert.equal(resolveToastDuration('info', 1800.4), 1800);
});

test('createToastItem normalizes whitespace and preserves Undo/Annuler action', () => {
  let called = false;
  const toast = createToastItem(
    {
      title: '  Proposition envoyée  ',
      message: '  Lien client copié dans le presse-papiers.  ',
      variant: 'success',
      action: {
        label: 'Annuler',
        onClick: () => {
          called = true;
        },
      },
    },
    1700000000000,
    () => 'toast-fixed-1'
  );

  assert.equal(toast.id, 'toast-fixed-1');
  assert.equal(toast.title, 'Proposition envoyée');
  assert.equal(toast.message, 'Lien client copié dans le presse-papiers.');
  assert.equal(toast.variant, 'success');
  assert.equal(toast.durationMs, DEFAULT_TOAST_DURATION_MS);
  assert.equal(toast.dismissible, true);
  assert.equal(toast.action?.label, 'Annuler');
  toast.action?.onClick();
  assert.equal(called, true);
});

test('enqueueToast evicts oldest toast beyond MAX_VISIBLE_TOASTS and deduplicates by id', () => {
  let queue: ToastItem[] = [];
  for (let i = 1; i <= MAX_VISIBLE_TOASTS; i += 1) {
    const res = enqueueToast(
      queue,
      createToastItem({ id: `t-${i}`, message: `Message ${i}` }, i)
    );
    queue = res.next;
    assert.deepEqual(res.evictedIds, []);
  }
  assert.equal(queue.length, MAX_VISIBLE_TOASTS);

  const overflow = enqueueToast(
    queue,
    createToastItem({ id: 't-6', message: 'Message 6' }, 6)
  );
  assert.deepEqual(overflow.evictedIds, ['t-1']);
  assert.deepEqual(
    overflow.next.map((t) => t.id),
    ['t-2', 't-3', 't-4', 't-5', 't-6']
  );

  const updated = enqueueToast(
    overflow.next,
    createToastItem({ id: 't-4', message: 'Updated 4', variant: 'warning' }, 7)
  );
  assert.deepEqual(updated.evictedIds, []);
  assert.equal(updated.next.length, MAX_VISIBLE_TOASTS);
  assert.equal(updated.next.find((t) => t.id === 't-4')?.message, 'Updated 4');
  assert.equal(updated.next.find((t) => t.id === 't-4')?.variant, 'warning');
});

test('removeToast removes matching id without mutating input array', () => {
  const initial = [
    createToastItem({ id: 'a', message: 'First' }, 1),
    createToastItem({ id: 'b', message: 'Second' }, 2),
  ];
  const after = removeToast(initial, 'a');
  assert.equal(initial.length, 2);
  assert.deepEqual(
    after.map((t) => t.id),
    ['b']
  );
  assert.deepEqual(
    removeToast(after, 'missing').map((t) => t.id),
    ['b']
  );
});
