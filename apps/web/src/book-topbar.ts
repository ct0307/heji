import { reactive, watch } from 'vue';
import type { BookDto } from '../../../packages/contracts/src/index.ts';
import { session } from './api.ts';
import type { SyncState } from './realtime-client.ts';

export type TopbarBooksStatus = 'idle' | 'loading' | 'loaded' | 'error';

export const bookTopbar = reactive<{
  book: { id: string; name: string } | null;
  syncState: SyncState | null;
  syncLabel: string;
  loading: boolean;
  onRefresh: (() => void) | null;
  books: BookDto[];
  booksStatus: TopbarBooksStatus;
  booksUserId: string | null;
  sessionVersion: number;
}>({
  book: null,
  syncState: null,
  syncLabel: '',
  loading: false,
  onRefresh: null,
  books: [],
  booksStatus: 'idle',
  booksUserId: null,
  sessionVersion: 0,
});

export function invalidateTopbarBooks() {
  bookTopbar.sessionVersion += 1;
  bookTopbar.books = [];
  bookTopbar.booksStatus = 'idle';
  bookTopbar.booksUserId = session.user?.id ?? null;
}

watch(() => session.user?.id ?? null, userId => {
  if (bookTopbar.booksUserId !== userId || !userId) {
    invalidateTopbarBooks();
    clearBookTopbar();
  }
}, { immediate: true, flush: 'sync' });

export function setBookTopbar(payload: {
  book: { id: string; name: string } | null;
  syncState: SyncState | null;
  syncLabel: string;
  loading: boolean;
  onRefresh: (() => void) | null;
}) {
  Object.assign(bookTopbar, payload);
}

export function clearBookTopbar() {
  setBookTopbar({ book: null, syncState: null, syncLabel: '', loading: false, onRefresh: null });
}

export function captureTopbarBooksToken(): { userId: string | null; version: number } {
  return { userId: session.user?.id ?? null, version: bookTopbar.sessionVersion };
}

export function isTopbarBooksTokenCurrent(token: { userId: string | null; version: number }): boolean {
  return !!token.userId && token.userId === (session.user?.id ?? null) && token.version === bookTopbar.sessionVersion;
}

export function setTopbarBooks(list: BookDto[], token?: { userId: string | null; version: number }) {
  const effectiveToken = token ?? captureTopbarBooksToken();
  if (!isTopbarBooksTokenCurrent(effectiveToken)) return false;
  bookTopbar.books = [...list];
  bookTopbar.booksUserId = effectiveToken.userId;
  bookTopbar.booksStatus = 'loaded';
  return true;
}

export function clearTopbarBooks() {
  invalidateTopbarBooks();
}
