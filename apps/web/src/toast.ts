import { reactive } from 'vue';

type Toast = { id: number; message: string };

export const toasts = reactive<Toast[]>([]);
const queue: Array<{ toast: Toast; durationMs: number }> = [];
const visibleLimit = 3;
let nextId = 1;
const timers = new Map<number, ReturnType<typeof setTimeout>>();
const deadlines = new Map<number, number>();
const remaining = new Map<number, number>();
const pauseState = { hover: false, focus: false };

export function dismissToast(id: number) {
  const timer = timers.get(id);
  if (timer !== undefined) clearTimeout(timer);
  timers.delete(id);
  deadlines.delete(id);
  remaining.delete(id);
  const index = toasts.findIndex(item => item.id === id);
  if (index < 0) return;
  toasts.splice(index, 1);
  fillAvailableSlots();
}

function arm(id: number, durationMs: number) {
  if (pauseState.hover || pauseState.focus) {
    remaining.set(id, durationMs);
    return;
  }
  remaining.delete(id);
  deadlines.set(id, Date.now() + durationMs);
  timers.set(id, setTimeout(() => dismissToast(id), durationMs));
}

function fillAvailableSlots() {
  while (toasts.length < visibleLimit) {
    const next = queue.shift();
    if (!next) return;
    toasts.push(next.toast);
    arm(next.toast.id, next.durationMs);
  }
}

export function showToast(message: string, durationMs = 4500) {
  const safeDuration = Math.max(4000, durationMs);
  const existing = toasts.find(item => item.message === message);
  if (existing) {
    const timer = timers.get(existing.id);
    if (timer !== undefined) clearTimeout(timer);
    timers.delete(existing.id);
    arm(existing.id, safeDuration);
    return;
  }
  queue.push({ toast: { id: nextId++, message }, durationMs: safeDuration });
  fillAvailableSlots();
}

export function setToastHoverPaused(value: boolean) {
  setPaused('hover', value);
}

export function setToastFocusPaused(value: boolean) {
  setPaused('focus', value);
}

function setPaused(source: keyof typeof pauseState, value: boolean) {
  const wasPaused = pauseState.hover || pauseState.focus;
  pauseState[source] = value;
  const isPaused = pauseState.hover || pauseState.focus;
  if (wasPaused === isPaused) return;
  if (isPaused) pauseTimers();
  else resumeTimers();
}

function pauseTimers() {
  const now = Date.now();
  for (const [id, timer] of timers) {
    clearTimeout(timer);
    timers.delete(id);
    remaining.set(id, Math.max(0, (deadlines.get(id) ?? now) - now));
  }
}

function resumeTimers() {
  for (const item of toasts) {
    const duration = remaining.get(item.id);
    if (duration !== undefined) arm(item.id, duration);
  }
}
