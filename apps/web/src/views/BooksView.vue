<script lang="ts">
import { watch } from 'vue';
import { session } from '../api.ts';

let invitationDraftUserId: string | null = null;
let invitationDraft = '';

watch(() => session.user?.id ?? null, userId => {
  if (invitationDraftUserId !== userId) {
    invitationDraftUserId = userId;
    invitationDraft = '';
  }
}, { immediate: true, flush: 'sync' });
</script>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { api } from '../api.ts';
import { invitationTokenFromLink } from '../invitation-link.ts';
import type { BookDto } from '../../../../packages/contracts/src/index.ts';
import { clearBookTopbar, setTopbarBooks } from '../book-topbar.ts';
import { LEDGER_COVER_PRESETS, defaultLedgerCover, saveLedgerCover } from '../ui-visuals.ts';
import type { AppearanceStorage } from '../appearance.ts';
import AppIcon from '../components/ui/AppIcon.vue';
import EmptyState from '../components/ui/EmptyState.vue';
import LedgerCoverIcon from '../components/ui/LedgerCoverIcon.vue';
import UiModal from '../components/ui/UiModal.vue';

const router = useRouter();
const books = ref<BookDto[]>([]);
const loading = ref(true);
const busy = ref(false);
const error = ref('');
const name = ref('');
const createOpen = ref(false);
const joinOpen = ref(false);
const createInput = ref<HTMLInputElement | null>(null);
const createTrigger = ref<HTMLButtonElement | null>(null);
const joinTrigger = ref<HTMLButtonElement | null>(null);
const invitationInput = ref<HTMLInputElement | null>(null);
const selectedCover = ref('');
const previewCover = computed(() => selectedCover.value || defaultLedgerCover(name.value));
const safeStorage: AppearanceStorage | undefined = (() => {
  try { return window.localStorage; } catch { return undefined; }
})();
async function load() {
  loading.value = true;
  error.value = '';
  try { books.value = await api<BookDto[]>('/books'); setTopbarBooks(books.value); }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '无法加载账本'; }
  finally { loading.value = false; }
}
async function openCreate() {
  name.value = '';
  selectedCover.value = '';
  createOpen.value = true;
  await nextTick();
  createInput.value?.focus();
}
function closeCreate() { if (!busy.value) createOpen.value = false; }
function restoreCreateFocus() { if (!createOpen.value) createTrigger.value?.focus({ preventScroll: true }); }
async function create() {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try {
    const book = await api<BookDto>('/books', 'POST', { name: name.value });
    if (selectedCover.value) saveLedgerCover(book.id, selectedCover.value, safeStorage);
    setTopbarBooks([...books.value, book]);
    createOpen.value = false;
    await router.push('/books/' + book.id);
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '无法创建账本'; }
  finally { busy.value = false; }
}

const invitationLink = ref('');
const joinError = ref('');
const joining = ref(false);
let booksViewMounted = false;
watch(() => session.user?.id ?? null, userId => {
  if (!userId) { invitationDraftUserId = null; invitationDraft = ''; invitationLink.value = ''; return; }
  if (invitationDraftUserId !== userId) { invitationDraftUserId = userId; invitationDraft = ''; }
  invitationLink.value = invitationDraft;
}, { immediate: true, flush: 'sync' });
watch(invitationLink, value => {
  const userId = session.user?.id ?? null;
  if (!userId) { invitationDraftUserId = null; invitationDraft = ''; return; }
  if (invitationDraftUserId === userId) invitationDraft = value;
}, { flush: 'sync' });
async function openJoin() {
  joinError.value = '';
  joinOpen.value = true;
  await nextTick();
  invitationInput.value?.focus();
}
function closeJoin() { if (!joining.value) joinOpen.value = false; }
function isBooksRoute() { return router.currentRoute.value.matched.some(record => record.path === '/books'); }
function showJoinFailure() { joinError.value = '暂时无法打开邀请，请重试。'; joinOpen.value = true; void nextTick(() => invitationInput.value?.focus()); }
function restoreJoinFocus() {
  if (booksViewMounted && !joining.value && isBooksRoute()) joinTrigger.value?.focus({ preventScroll: true });
}
async function continueJoin() {
  if (joining.value) return;
  const token = invitationTokenFromLink(invitationLink.value, window.location.origin);
  if (!token) { joinError.value = '邀请链接无效，请粘贴当前站点的完整邀请链接，不要附加查询参数。'; return; }
  joining.value = true;
  joinError.value = '';
  joinOpen.value = false;
  try {
    const failure = await router.push('/join#' + token);
    if (failure && booksViewMounted && isBooksRoute()) showJoinFailure();
  } catch { if (booksViewMounted && isBooksRoute()) showJoinFailure(); }
  finally {
    joining.value = false;
    if (booksViewMounted && isBooksRoute() && !joinOpen.value) showJoinFailure();
  }
}
onMounted(() => { booksViewMounted = true; void load(); });
onBeforeUnmount(() => { booksViewMounted = false; });
</script>

<template>
  <header class="page-heading books-heading">
    <div><h1>我的账本</h1><p class="muted">聚餐、旅行、合租，各有一本清楚的账。</p></div>
    <button ref="joinTrigger" type="button" class="secondary join-book-trigger" aria-haspopup="dialog" @click="openJoin">加入账本</button>
  </header>
  <p v-if="error" class="error" role="alert">{{ error }} <button class="text-button" @click="load">重新加载</button></p>
  <p v-if="loading" role="status">正在加载账本…</p>
  <template v-else>
    <div v-if="books.length" class="book-grid">
      <RouterLink v-for="book in books" :key="book.id" class="panel book-card" :to="'/books/'+book.id">
        <div class="book-card-top"><LedgerCoverIcon :book-id="book.id" :name="book.name" size="md" /><span class="status-pill" :class="{ 'is-archived': book.isArchived }">{{ book.isArchived ? '已归档' : '共享账本' }}</span></div>
        <h2>{{ book.name }}</h2>
        <span class="book-card-action"><span>进入账本</span><AppIcon name="arrow-right" :size="15" /></span>
      </RouterLink>
      <button ref="createTrigger" type="button" class="create-book-trigger" aria-haspopup="dialog" @click="openCreate"><span class="create-book-plus" aria-hidden="true"><AppIcon name="plus" :size="20" /></span><strong>新建一本账</strong><span class="muted small">聚餐、旅行或合租分摊</span></button>
    </div>
    <div v-else-if="!error" class="books-empty">
      <EmptyState emoji="📒" title="一起记下第一笔共同开销" description="先创建账本，再邀请朋友加入。收到邀请时，直接打开或粘贴邀请链接。" />
      <button ref="createTrigger" type="button" class="create-book-trigger" aria-haspopup="dialog" @click="openCreate"><span class="create-book-plus" aria-hidden="true"><AppIcon name="plus" :size="20" /></span><strong>新建一本账</strong><span class="muted small">聚餐、旅行或合租分摊</span></button>
    </div>
  </template>

  <UiModal :open="createOpen" title="新建一本账" max-width="400px" :locked="busy" close-label="关闭新建账本" @request-close="closeCreate" @close="restoreCreateFocus">
    <form class="book-create-form" @submit.prevent="create">
      <label>账本名称<input ref="createInput" v-model="name" maxlength="80" autofocus placeholder="例如：杭州周末、合租日常" required></label>
      <fieldset class="cover-picker"><legend>封面图标（可选）</legend><div class="cover-presets"><button v-for="cover in LEDGER_COVER_PRESETS" :key="cover" type="button" :class="{ selected: previewCover === cover && (selectedCover === cover || !selectedCover) }" :aria-pressed="previewCover === cover && (selectedCover === cover || !selectedCover)" :aria-label="'选择封面图标 ' + cover" @click="selectedCover = cover"><span>{{ cover }}</span></button></div><p class="cover-preview"><span>封面预览</span><span class="cover-preview-icon" aria-hidden="true">{{ previewCover }}</span></p></fieldset>
      <div class="book-modal-actions"><button type="button" class="secondary" :disabled="busy" @click="closeCreate">取消</button><button type="submit" class="primary" :disabled="busy">{{ busy ? '创建中…' : '创建账本' }}</button></div>
    </form>
  </UiModal>

  <UiModal :open="joinOpen" title="加入账本" max-width="440px" :locked="joining" close-label="关闭加入账本" @request-close="closeJoin" @close="restoreJoinFocus">
    <p class="muted join-modal-description">粘贴朋友发来的邀请链接，继续后先核对账本，再确认加入。</p>
    <form class="join-modal-form" @submit.prevent="continueJoin">
      <label>邀请链接<input ref="invitationInput" v-model="invitationLink" type="text" inputmode="url" autocomplete="off" spellcheck="false" autofocus placeholder="粘贴完整邀请链接" :aria-invalid="joinError ? 'true' : undefined" :aria-describedby="joinError ? 'join-book-error' : undefined"></label>
      <p v-if="joinError" id="join-book-error" class="error" role="alert">{{ joinError }}</p>
      <div class="book-modal-actions"><button type="button" class="secondary" :disabled="joining" @click="closeJoin">取消</button><button type="submit" class="primary" :disabled="joining">继续</button></div>
    </form>
  </UiModal>
</template>

<style scoped>
.book-card { display: flex; flex-direction: column; min-height: 210px; padding: 20px; border-radius: 20px; background: var(--bg-surface); text-decoration: none; color: var(--text-primary); box-shadow: var(--shadow-card); transition: transform var(--transition-soft), box-shadow var(--transition-soft); }
.book-card:hover { transform: translateY(-2px); box-shadow: var(--shadow-card-hover); }
.book-card-top { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.book-card h2 { margin: 22px 0 auto; overflow-wrap: anywhere; font-size: 1.25rem; }
.book-card-action { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 20px; color: var(--brand-primary); font-weight: 650; }
.status-pill.is-archived { background: var(--bg-subtle); color: var(--text-secondary); }
.create-book-trigger { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; min-height: 210px; padding: 20px; border: 1.5px dashed color-mix(in srgb, var(--brand-primary) 35%, var(--border-hairline)); border-radius: 20px; background: color-mix(in srgb, var(--bg-surface) 70%, transparent); color: var(--text-primary); cursor: pointer; }
.create-book-trigger:hover { background: var(--bg-surface); border-color: var(--brand-primary); }
.create-book-plus { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 50%; background: var(--bg-accent-soft); color: var(--brand-primary); }
.create-book-trigger strong { font-size: 1rem; }
.books-empty { display: grid; grid-template-columns: minmax(0, 1fr) minmax(220px, 280px); align-items: stretch; gap: 20px; }
.books-empty .create-book-trigger { min-height: 100%; }
.book-create-form, .join-modal-form { display: grid; gap: 20px; }
.cover-picker { min-width: 0; margin: 0; padding: 0; border: 0; }
.cover-picker legend { margin-bottom: 10px; font-weight: 600; }
.cover-presets { display: flex; flex-wrap: wrap; gap: 8px; }
.cover-presets button { display: grid; place-items: center; width: 44px; height: 44px; border: 1px solid var(--border-hairline); border-radius: 999px; background: var(--bg-subtle); font-size: 20px; cursor: pointer; }
.cover-presets button.selected { border-color: var(--brand-primary); box-shadow: 0 0 0 2px color-mix(in srgb, var(--brand-primary) 18%, transparent); }
.cover-preview { display: flex; align-items: center; gap: 10px; margin: 12px 0 0; color: var(--text-secondary); font-size: 13px; }
.cover-preview-icon { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 10px; background: var(--bg-subtle); font-size: 20px; }
.book-modal-actions { display: flex; justify-content: flex-end; gap: 10px; padding-top: 14px; border-top: 1px solid var(--border-hairline); }
.book-modal-actions button { min-height: 44px; min-width: 88px; }
.join-modal-description { margin: 0 0 18px; line-height: 1.7; }
.join-modal-form .error { margin: 0; overflow-wrap: anywhere; }
@media (max-width: 639px) { .books-empty { grid-template-columns: 1fr; } .books-empty .create-book-trigger { min-height: 180px; } }
</style>
