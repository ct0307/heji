<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api, session, logout } from './api.ts';
import type { BookDto } from '../../../packages/contracts/src/index.ts';
import { bookTopbar, clearTopbarBooks } from './book-topbar.ts';
import AppearanceSettings from './components/AppearanceSettings.vue';
import BrandMark from './components/BrandMark.vue';
import AppIcon from './components/ui/AppIcon.vue';
import LedgerCoverIcon from './components/ui/LedgerCoverIcon.vue';
import MemberAvatar from './components/ui/MemberAvatar.vue';
import { toasts, dismissToast, setToastHoverPaused, setToastFocusPaused } from './toast.ts';

const router = useRouter();
const route = useRoute();
const error = ref('');
const busy = ref(false);
const scrolled = ref(false);
const switcherOpen = ref(false);
const accountMenuOpen = ref(false);
const switcherRoot = ref<HTMLElement | null>(null);
const switcherTrigger = ref<HTMLButtonElement | null>(null);
const accountRoot = ref<HTMLElement | null>(null);
const accountTrigger = ref<HTMLButtonElement | null>(null);
const isBookRoute = computed(() => route.path.startsWith('/books/'));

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
function closeMenus() { switcherOpen.value = false; accountMenuOpen.value = false; }
async function toggleSwitcher() {
  accountMenuOpen.value = false;
  switcherOpen.value = !switcherOpen.value;
  if (!switcherOpen.value || bookTopbar.booksLoaded) return;
  try { bookTopbar.books = await api<BookDto[]>('/books'); bookTopbar.booksLoaded = true; }
  catch { bookTopbar.books = []; bookTopbar.booksLoaded = true; }
}
async function selectBook(book: BookDto) {
  closeMenus();
  await router.push('/books/' + book.id);
}
async function signOut() {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { clearTopbarBooks(); await logout(); await router.replace('/login'); }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '无法退出，请重试'; }
  finally { busy.value = false; }
}
function onToastFocusOut(event: FocusEvent) {
  if (!(event.currentTarget as HTMLElement | null)?.contains(event.relatedTarget as Node | null)) setToastFocusPaused(false);
}
function closeToast(event: MouseEvent, id: number) {
  (event.currentTarget as HTMLButtonElement).blur();
  dismissToast(id);
}
watch(() => route.fullPath, closeMenus);
onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true });
  document.addEventListener('pointerdown', onDocumentPointer);
  document.addEventListener('keydown', onDocumentKey);
  onScroll();
});
onBeforeUnmount(() => {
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
              <button ref="switcherTrigger" type="button" class="book-switcher" aria-haspopup="menu" :aria-expanded="switcherOpen" @click="toggleSwitcher">
                <span>{{ bookTopbar.book.name }}</span><AppIcon name="chevron-down" :size="15" />
              </button>
              <div v-if="switcherOpen" class="topbar-menu book-switcher-menu" role="menu">
                <button v-for="book in bookTopbar.books" :key="book.id" type="button" role="menuitem" class="book-switcher-item" @click="selectBook(book)">
                  <LedgerCoverIcon :book-id="book.id" :name="book.name" size="sm" /><span>{{ book.name }}</span><AppIcon v-if="book.id === bookTopbar.book.id" name="check" :size="15" />
                </button>
                <RouterLink class="topbar-menu-link" to="/books" role="menuitem" @click="closeMenus">查看全部账本</RouterLink>
              </div>
            </div>
          </template>
        </div>
        <div class="topbar-right">
          <button v-if="isBookRoute && bookTopbar.syncState" type="button" class="topbar-sync" role="status" :data-state="bookTopbar.syncState" :title="bookTopbar.syncLabel" :aria-label="bookTopbar.syncLabel + '，点击手动刷新'" :disabled="bookTopbar.loading" @click="bookTopbar.onRefresh?.()">
            <span v-if="bookTopbar.syncState === 'live'" class="sync-live-dot" aria-hidden="true"></span>
            <span>{{ bookTopbar.syncState === 'live' ? '已同步' : bookTopbar.syncState === 'connecting' ? '连接中…' : bookTopbar.syncState === 'offline' ? '连接中断 · 重试' : '同步已停止' }}</span>
          </button>
          <AppearanceSettings />
          <div ref="accountRoot" class="topbar-menu-root account-menu-root">
            <button ref="accountTrigger" type="button" class="account-trigger" aria-haspopup="menu" :aria-expanded="accountMenuOpen" :aria-label="'账号菜单：' + session.user.displayName" @click="accountMenuOpen = !accountMenuOpen; switcherOpen = false"><MemberAvatar :name="session.user.displayName" size="sm" /></button>
            <div v-if="accountMenuOpen" class="topbar-menu account-menu" role="menu">
              <strong class="account-menu-name">{{ session.user.displayName }}</strong>
              <span v-if="session.user.email" class="account-menu-email">{{ session.user.email }}</span>
              <button type="button" role="menuitem" class="account-menu-signout" :disabled="busy" @click="signOut">退出登录</button>
            </div>
          </div>
        </div>
      </div>
    </header>
    <header v-else class="public-header"><RouterLink class="brand" to="/"><BrandMark /><span>合记</span></RouterLink><span class="muted small public-tagline">共同开销，清楚记下</span><AppearanceSettings /></header>
    <main id="content" class="journal-main" tabindex="-1"><p v-if="error" class="error" role="alert">{{ error }}</p><RouterView /></main>
  </div>
  <div class="toast-stack" aria-label="操作反馈" @mouseenter="setToastHoverPaused(true)" @mouseleave="setToastHoverPaused(false)" @focusin="setToastFocusPaused(true)" @focusout="onToastFocusOut">
    <div v-for="toast in toasts" :key="toast.id" class="toast-item" role="status" aria-live="polite"><span>{{ toast.message }}</span><button class="toast-close" type="button" aria-label="关闭提示" @click="closeToast($event, toast.id)">×</button></div>
  </div>
</template>

<style scoped>
.topbar-menu-root { position: relative; }
.topbar-menu { position: absolute; z-index: 30; top: calc(100% + 8px); right: 0; min-width: 220px; padding: 8px; border: 1px solid var(--border-hairline); border-radius: 16px; background: var(--bg-surface); box-shadow: var(--shadow-card-hover); }
.book-switcher-menu { left: 0; right: auto; }
.book-switcher-item, .topbar-menu-link, .account-menu-signout { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 5px 10px; border: 0; border-radius: 10px; background: transparent; color: var(--text-primary); text-align: left; text-decoration: none; cursor: pointer; }
.book-switcher-item span:nth-child(2) { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.book-switcher-item:hover, .topbar-menu-link:hover, .account-menu-signout:hover { background: var(--bg-subtle); }
.account-menu { display: grid; gap: 4px; }
.account-menu-name, .account-menu-email { padding: 4px 10px; overflow-wrap: anywhere; }
.account-menu-email { color: var(--text-secondary); font-size: 13px; }
.account-menu-signout { margin-top: 4px; border-top: 1px solid var(--border-hairline); border-radius: 0 0 10px 10px; }
</style>
