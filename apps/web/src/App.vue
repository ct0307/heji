<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api, session, logout } from './api.ts';
import type { BookDto } from '../../../packages/contracts/src/index.ts';
import { bookTopbar, captureTopbarBooksToken, clearTopbarBooks, isTopbarBooksTokenCurrent, setTopbarBooks } from './book-topbar.ts';
import AppearanceSettings from './components/AppearanceSettings.vue';
import AccountSettingsModal from './components/AccountSettingsModal.vue';
import BrandMark from './components/BrandMark.vue';
import AppIcon from './components/ui/AppIcon.vue';
import LedgerCoverIcon from './components/ui/LedgerCoverIcon.vue';
import MemberAvatar from './components/ui/MemberAvatar.vue';
import { toasts, dismissToast, setToastHoverPaused, setToastFocusPaused } from './toast.ts';
import { bindVisualViewport } from './viewport.ts';

const router = useRouter();
const route = useRoute();
const error = ref('');
const busy = ref(false);
const scrolled = ref(false);
const switcherOpen = ref(false);
const switcherError = ref('');
const failedNavBook = ref<BookDto | null>(null);
const accountMenuOpen = ref(false);
const accountSettingsOpen = ref(false);
const switcherRoot = ref<HTMLElement | null>(null);
const switcherTrigger = ref<HTMLButtonElement | null>(null);
const accountRoot = ref<HTMLElement | null>(null);
const accountTrigger = ref<HTMLButtonElement | null>(null);
const switcherPanelId = useId();
const accountPanelId = useId();
const syncTooltipId = useId();
const isBookRoute = computed(() => route.path.startsWith('/books/'));
const isDemoUser = computed(() => Boolean(session.user?.email.toLowerCase().endsWith('@demo.heji.invalid')));
let booksFetch: { version: number; promise: Promise<void> } | null = null;

function onScroll() { scrolled.value = window.scrollY > 4; }
function onDocumentPointer(event: PointerEvent) {
  const target = event.target as Node | null;
  if (switcherOpen.value && target && !switcherRoot.value?.contains(target)) switcherOpen.value = false;
  if (accountMenuOpen.value && target && !accountRoot.value?.contains(target)) accountMenuOpen.value = false;
}
function onDocumentKey(event: KeyboardEvent) {
  if (event.key !== 'Escape') return;
  if (switcherOpen.value) { switcherOpen.value = false; switcherTrigger.value?.focus({ preventScroll: true }); }
  if (accountMenuOpen.value) { accountMenuOpen.value = false; accountTrigger.value?.focus({ preventScroll: true }); }
}
function closeMenus() { switcherOpen.value = false; accountMenuOpen.value = false; failedNavBook.value = null; }
function openAccountSettings() {
  accountMenuOpen.value = false;
  accountTrigger.value?.focus({ preventScroll: true });
  accountSettingsOpen.value = true;
}

async function loadSwitcherBooks() {
  const token = captureTopbarBooksToken();
  if (!token.userId) return;
  if (booksFetch && booksFetch.version === token.version) return booksFetch.promise;
  bookTopbar.booksStatus = 'loading';
  switcherError.value = '';
  failedNavBook.value = null;
  let entry: { version: number; promise: Promise<void> } | null = null;
  const run = (async () => {
    try {
      const list = await api<BookDto[]>('/books');
      setTopbarBooks(list, token);
    } catch {
      if (isTopbarBooksTokenCurrent(token)) {
        bookTopbar.booksStatus = 'error';
        switcherError.value = '无法读取账本列表';
      }
    } finally {
      if (booksFetch === entry) booksFetch = null;
    }
  })();
  entry = { version: token.version, promise: run };
  booksFetch = entry;
  return run;
}

async function toggleSwitcher() {
  accountMenuOpen.value = false;
  switcherOpen.value = !switcherOpen.value;
  if (!switcherOpen.value) { failedNavBook.value = null; return; }
  if (bookTopbar.booksStatus === 'idle' || bookTopbar.booksStatus === 'error') {
    await loadSwitcherBooks();
  }
}

async function selectBook(book: BookDto) {
  switcherError.value = '';
  failedNavBook.value = null;
  if (book.id === bookTopbar.book?.id) {
    closeMenus();
    return;
  }
  try {
    const failure = await router.push('/books/' + book.id);
    if (failure) {
      failedNavBook.value = book;
      switcherError.value = '切换账本未完成，请重试';
      return;
    }
    closeMenus();
  } catch {
    failedNavBook.value = book;
    switcherError.value = '切换账本未完成，请重试';
  }
}

function retrySwitcherAction() {
  if (failedNavBook.value) void selectBook(failedNavBook.value);
  else void loadSwitcherBooks();
}

async function signOut() {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try {
    clearTopbarBooks();
    await logout();
    clearTopbarBooks();
    await router.replace('/login');
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '无法退出，请重试';
  } finally {
    busy.value = false;
  }
}

function onToastFocusOut(event: FocusEvent) {
  if (!(event.currentTarget as HTMLElement | null)?.contains(event.relatedTarget as Node | null)) setToastFocusPaused(false);
}
function closeToast(event: MouseEvent, id: number) {
  (event.currentTarget as HTMLButtonElement).blur();
  dismissToast(id);
}

watch(() => route.fullPath, closeMenus);
let unbindViewport: (() => void) | undefined;
onMounted(() => {
  unbindViewport = bindVisualViewport();
  window.addEventListener('scroll', onScroll, { passive: true });
  document.addEventListener('pointerdown', onDocumentPointer);
  document.addEventListener('keydown', onDocumentKey);
  onScroll();
});
onBeforeUnmount(() => {
  unbindViewport?.();
  window.removeEventListener('scroll', onScroll);
  document.removeEventListener('pointerdown', onDocumentPointer);
  document.removeEventListener('keydown', onDocumentKey);
});
</script>

<template>
  <a class="skip-link" href="#content">跳到主要内容</a>
  <div :class="[session.user ? 'app-shell' : 'public-shell', session.user && isBookRoute ? 'book-route-shell' : '']">
    <header v-if="session.user" class="app-topbar" :class="{ 'is-scrolled': scrolled }">
      <div class="topbar-inner">
        <div class="topbar-left">
          <RouterLink class="brand" to="/books"><BrandMark /><span>合记</span></RouterLink>
          <template v-if="isBookRoute && bookTopbar.book">
            <span class="topbar-divider" aria-hidden="true">/</span>
            <div ref="switcherRoot" class="topbar-menu-root">
              <button ref="switcherTrigger" type="button" class="book-switcher" :aria-expanded="switcherOpen" :aria-controls="switcherPanelId" @click="toggleSwitcher">
                <span class="switcher-name">{{ bookTopbar.book.name }}</span>
                <span class="switcher-label">切换账本</span>
                <AppIcon name="chevron-down" :size="15" />
              </button>
              <div v-if="switcherOpen" :id="switcherPanelId" class="topbar-menu book-switcher-menu" aria-label="快速切换账本">
                <p v-if="bookTopbar.booksStatus === 'loading'" class="topbar-menu-note" role="status">正在读取账本…</p>
                <p v-else-if="switcherError" class="topbar-menu-error" role="alert">{{ switcherError }} <button type="button" class="text-button" @click="retrySwitcherAction">重试</button></p>
                <button v-for="book in bookTopbar.books" :key="book.id" type="button" class="book-switcher-item" @click="selectBook(book)">
                  <LedgerCoverIcon :book-id="book.id" :name="book.name" size="sm" /><span>{{ book.name }}</span><AppIcon v-if="book.id === bookTopbar.book.id" name="check" :size="15" />
                </button>
                <RouterLink class="topbar-menu-link" to="/books" @click="closeMenus">查看全部账本</RouterLink>
              </div>
            </div>
          </template>
        </div>
        <div class="topbar-right">
          <div v-if="isBookRoute && bookTopbar.syncState" class="topbar-sync-wrap">
            <span class="sr-only" role="status" aria-live="polite" :data-state="bookTopbar.syncState">{{ bookTopbar.syncLabel }}</span>
            <button
              type="button"
              class="topbar-sync"
              :data-state="bookTopbar.syncState"
              :title="bookTopbar.syncLabel"
              :aria-label="bookTopbar.syncLabel + '，点击手动刷新'"
              :aria-describedby="syncTooltipId"
              :disabled="bookTopbar.loading"
              @click="bookTopbar.onRefresh?.()"
            >
              <span v-if="bookTopbar.syncState === 'live'" class="sync-live-dot" aria-hidden="true"></span>
              <span>{{ bookTopbar.syncState === 'live' ? '已同步' : bookTopbar.syncState === 'connecting' ? '连接中…' : bookTopbar.syncState === 'offline' ? '连接中断 · 重试' : '同步已停止' }}</span>
            </button>
            <span :id="syncTooltipId" class="topbar-sync-tip" role="tooltip">{{ bookTopbar.syncLabel }}</span>
          </div>
          <AppearanceSettings />
          <div ref="accountRoot" class="topbar-menu-root account-menu-root">
            <button ref="accountTrigger" type="button" class="account-trigger" :aria-expanded="accountMenuOpen" :aria-controls="accountPanelId" :aria-label="'账号菜单：' + session.user.displayName" @click="accountMenuOpen = !accountMenuOpen; switcherOpen = false">
              <MemberAvatar :name="session.user.displayName" size="sm" />
            </button>
            <div v-if="accountMenuOpen" :id="accountPanelId" class="topbar-menu account-menu" aria-label="账号选项">
              <strong class="account-menu-name">{{ session.user.displayName }}</strong>
              <span v-if="session.user.email" class="account-menu-email">{{ session.user.email }}</span>
              <button type="button" class="account-menu-item" @click="openAccountSettings">账号设置</button>
              <button type="button" class="account-menu-signout" :disabled="busy" @click="signOut">退出登录</button>
            </div>
          </div>
        </div>
      </div>
    </header>
    <header v-else class="public-header"><RouterLink class="brand" to="/"><BrandMark /><span>合记</span></RouterLink><span class="muted small public-tagline">共同开销，清楚记下</span><AppearanceSettings /></header>
    <main id="content" class="journal-main" tabindex="-1">
      <div v-if="session.user && isDemoUser" class="demo-mode-banner" role="status">
        <AppIcon name="info" :size="16" />
        <span>体验模式 · 当前为隔离演示账本，临时数据将在过期后定期自动清理</span>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <RouterView />
    </main>
  </div>
  <AccountSettingsModal :open="accountSettingsOpen" @close="accountSettingsOpen = false" />
  <div class="toast-stack" aria-label="操作反馈" @mouseenter="setToastHoverPaused(true)" @mouseleave="setToastHoverPaused(false)" @focusin="setToastFocusPaused(true)" @focusout="onToastFocusOut">
    <div v-for="toast in toasts" :key="toast.id" class="toast-item" role="status" aria-live="polite"><span>{{ toast.message }}</span><button class="toast-close" type="button" aria-label="关闭提示" @click="closeToast($event, toast.id)">×</button></div>
  </div>
</template>

<style scoped>
.topbar-menu-root, .topbar-sync-wrap { position: relative; }
.topbar-sync-tip {
  position: absolute;
  top: calc(100% + 8px);
  right: 0;
  z-index: 35;
  width: max-content;
  max-width: min(260px, 80vw);
  padding: 6px 10px;
  border: 1px solid var(--border-hairline);
  border-radius: 10px;
  background: var(--text-primary);
  color: var(--bg-surface);
  font-size: 12px;
  line-height: 1.5;
  white-space: normal;
  opacity: 0;
  pointer-events: none;
  transform: translateY(-2px);
  transition: opacity var(--transition-soft), transform var(--transition-soft);
}
.topbar-sync-wrap:hover .topbar-sync-tip,
.topbar-sync-wrap:focus-within .topbar-sync-tip {
  opacity: 1;
  transform: translateY(0);
}
.topbar-menu { position: absolute; z-index: 30; top: calc(100% + 8px); right: 0; min-width: 220px; padding: 8px; border: 1px solid var(--border-hairline); border-radius: 16px; background: var(--bg-surface); box-shadow: var(--shadow-card-hover); }
.book-switcher-menu { left: 0; right: auto; }
.topbar-menu-note, .topbar-menu-error { margin: 0; padding: 6px 10px; font-size: 12px; line-height: 1.6; }
.topbar-menu-note { color: var(--text-secondary); }
.topbar-menu-error { color: var(--danger); }
.book-switcher-item, .topbar-menu-link, .account-menu-item, .account-menu-signout { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 5px 10px; border: 0; border-radius: 10px; background: transparent; color: var(--text-primary); text-align: left; text-decoration: none; cursor: pointer; }
.book-switcher-item span:nth-child(2) { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.book-switcher-item:hover, .topbar-menu-link:hover, .account-menu-item:hover, .account-menu-signout:hover { background: var(--bg-subtle); }
.account-menu { display: grid; gap: 4px; }
.account-menu-name, .account-menu-email { padding: 4px 10px; overflow-wrap: anywhere; }
.account-menu-email { color: var(--text-secondary); font-size: 13px; }
.account-menu-item { margin-top: 4px; border-top: 1px solid var(--border-hairline); border-radius: 10px; }
.account-menu-signout { border-radius: 0 0 10px 10px; }
</style>
