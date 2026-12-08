import { reactive } from 'vue';
import type { BookDto } from '../../../packages/contracts/src/index.ts';
import type { SyncState } from './realtime-client.ts';

export const bookTopbar = reactive<{
  book: { id: string; name: string } | null;
  syncState: SyncState | null;
  syncLabel: string;
  loading: boolean;
  onRefresh: (() => void) | null;
  books: BookDto[];
  booksLoaded: boolean;
}>({
  book: null,
  syncState: null,
  syncLabel: '',
  loading: false,
  onRefresh: null,
  books: [],
  booksLoaded: false,
});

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

export function setTopbarBooks(list: BookDto[]) {
  bookTopbar.books = list;
  bookTopbar.booksLoaded = true;
}

export function clearTopbarBooks() {
  bookTopbar.books = [];
  bookTopbar.booksLoaded = false;
}
