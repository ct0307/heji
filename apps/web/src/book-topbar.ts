import { reactive, watch } from 'vue';
import type { BookDto } from '../../../packages/contracts/src/index.ts';
import { session } from './api.ts';
import type { SyncState } from './realtime-client.ts';

export type TopbarBooksStatus = 'idle' | 'loading' | 'loaded' | 'error';

export interface TopbarBooksToken {
  userId: string | null;
  version: number;
  writeVersion: number;
}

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
  booksWriteVersion: number;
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
  booksWriteVersion: 0,
});

export function invalidateTopbarBooks() {
  bookTopbar.sessionVersion += 1;
  bookTopbar.booksWriteVersion += 1;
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
  if (payload.book && bookTopbar.booksStatus === 'loaded' && !bookTopbar.books.some(b => b.id === payload.book!.id)) {
    bookTopbar.booksWriteVersion += 1;
    bookTopbar.booksStatus = 'idle';
  }
}

export function clearBookTopbar() {
  Object.assign(bookTopbar, { book: null, syncState: null, syncLabel: '', loading: false, onRefresh: null });
}

export function captureTopbarBooksToken(): TopbarBooksToken {
  return {
    userId: session.user?.id ?? null,
    version: bookTopbar.sessionVersion,
    writeVersion: bookTopbar.booksWriteVersion,
  };
}

export function isTopbarBooksSessionCurrent(token: TopbarBooksToken): boolean {
  return !!token.userId && token.userId === (session.user?.id ?? null) && token.version === bookTopbar.sessionVersion;
}

export function isTopbarBooksTokenCurrent(token: TopbarBooksToken): boolean {
  return isTopbarBooksSessionCurrent(token) && token.writeVersion === bookTopbar.booksWriteVersion;
}

export function setTopbarBooks(list: BookDto[], token?: TopbarBooksToken, options?: { forceCurrentSession?: boolean }): boolean {
  const effectiveToken = token ?? captureTopbarBooksToken();
  const valid = options?.forceCurrentSession
    ? isTopbarBooksSessionCurrent(effectiveToken)
    : isTopbarBooksTokenCurrent(effectiveToken);
  if (!valid) return false;
  bookTopbar.booksWriteVersion += 1;
  bookTopbar.books = [...list];
  bookTopbar.booksUserId = effectiveToken.userId;
  bookTopbar.booksStatus = 'loaded';
  return true;
}

export function clearTopbarBooks() {
  invalidateTopbarBooks();
}
