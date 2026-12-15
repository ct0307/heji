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
import { captureTopbarBooksToken, isTopbarBooksSessionCurrent, isTopbarBooksTokenCurrent, setTopbarBooks } from '../book-topbar.ts';
import { LEDGER_COVER_PRESETS, defaultLedgerCover, saveLedgerCover } from '../ui-visuals.ts';
import type { AppearanceStorage } from '../appearance.ts';
import { showToast } from '../toast.ts';
import AppIcon from '../components/ui/AppIcon.vue';
import EmptyState from '../components/ui/EmptyState.vue';
import LedgerCoverIcon from '../components/ui/LedgerCoverIcon.vue';
import UiModal from '../components/ui/UiModal.vue';

const router = useRouter();
const books = ref<BookDto[]>([]);
const loading = ref(true);
const busy = ref(false);
const error = ref('');
const createError = ref('');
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
let loadSeq = 0;

async function load() {
  const current = ++loadSeq;
  const token = captureTopbarBooksToken();
  loading.value = true;
  error.value = '';
  try {
    const list = await api<BookDto[]>('/books');
    if (current !== loadSeq || !isTopbarBooksTokenCurrent(token)) return;
    books.value = list;
    setTopbarBooks(list, token);
  } catch (cause) {
    if (current === loadSeq) error.value = cause instanceof Error ? cause.message : '无法加载账本';
  } finally {
    if (current === loadSeq) loading.value = false;
  }
}

async function openCreate() {
  name.value = '';
  selectedCover.value = '';
  createError.value = '';
  createOpen.value = true;
  await nextTick();
  createInput.value?.focus();
}
function closeCreate() { if (!busy.value) createOpen.value = false; }

async function create() {
  if (busy.value) return;
  const submittedName = name.value;
  const submittedCover = selectedCover.value;
  const token = captureTopbarBooksToken();
  busy.value = true;
  createError.value = '';
  try {
    const book = await api<BookDto>('/books', 'POST', { name: submittedName });
    const sessionStillValid = isTopbarBooksSessionCurrent(token);
    if (sessionStillValid) {
      if (submittedCover && !saveLedgerCover(book.id, submittedCover, safeStorage)) {
        showToast('账本已创建，当前浏览器无法保存自定义封面，已使用默认封面。');
      }
      books.value = [...books.value, book];
      setTopbarBooks(books.value, token, { forceCurrentSession: true });
    }
    if (!booksViewMounted || !isBooksRoute() || !sessionStillValid) return;
    createOpen.value = false;
    try {
      const failure = await router.push('/books/' + book.id);
      if (failure && booksViewMounted && isBooksRoute()) {
        error.value = '账本已创建，但未能自动进入，请点击下方账本卡片进入。';
      }
    } catch {
      if (booksViewMounted && isBooksRoute()) {
        error.value = '账本已创建，但未能自动进入，请点击下方账本卡片进入。';
      }
    }
  } catch (cause) {
    if (booksViewMounted && isTopbarBooksSessionCurrent(token)) {
      createError.value = cause instanceof Error ? cause.message : '无法创建账本，请重试';
    }
  } finally {
    busy.value = false;
  }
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
onBeforeUnmount(() => { booksViewMounted = false; loadSeq++; });
</script>

<template>
  <header class="page-heading books-heading">
    <div class="books-title">
      <h1>我的账本</h1>
      <span v-if="books.length && !loading && !error" class="books-count">{{ books.length }} 本</span>
    </div>
    <button ref="joinTrigger" type="button" class="secondary join-book-trigger" aria-haspopup="dialog" @click="openJoin">
      <AppIcon name="users" :size="18" />加入账本
    </button>
  </header>
  <p v-if="error" class="error" role="alert">{{ error }} <button class="text-button" @click="load">重新加载</button></p>
  <div v-if="loading && !books.length" class="skeleton-book-grid">
    <span class="sr-only" role="status">正在加载账本…</span>
    <div v-for="n in 3" :key="n" class="skeleton-book-card" aria-hidden="true">
      <span class="skeleton-block skeleton-cover"></span>
      <span class="skeleton-block skeleton-line"></span>
      <span class="skeleton-block skeleton-line short"></span>
    </div>
  </div>
  <template v-else>
    <div v-if="books.length" class="book-grid">
      <RouterLink v-for="book in books" :key="book.id" class="panel book-card" :class="{ 'is-archived': book.isArchived }" :to="'/books/'+book.id">
        <LedgerCoverIcon :book-id="book.id" :name="book.name" size="md" />
        <div class="book-card-copy">
          <h2>{{ book.name }}</h2>
          <span class="book-card-state">{{ book.isArchived ? '已归档 · 仅可查看' : '共享账本' }}</span>
        </div>
        <AppIcon name="chevron-right" :size="19" />
      </RouterLink>
      <button ref="createTrigger" type="button" class="create-book-trigger" aria-haspopup="dialog" @click="openCreate">
        <AppIcon name="plus" :size="21" />新建一本账
      </button>
    </div>
    <div v-else-if="!error" class="books-empty panel">
      <EmptyState icon="book" title="一起记下第一笔共同开销" description="创建账本后就能邀请朋友。已有邀请链接？点击上方的「加入账本」。">
        <template #action>
          <button ref="createTrigger" type="button" class="primary" aria-haspopup="dialog" @click="openCreate">
            <AppIcon name="plus" :size="18" />新建一本账
          </button>
        </template>
      </EmptyState>
    </div>
  </template>

  <UiModal :open="createOpen" title="新建一本账" max-width="400px" :locked="busy" close-label="关闭新建账本" @request-close="closeCreate">
    <form class="book-create-form" @submit.prevent="create">
      <fieldset class="book-create-fieldset" :disabled="busy">
        <legend class="sr-only">新建账本表单</legend>
        <label>账本名称<input ref="createInput" v-model="name" maxlength="80" autofocus placeholder="例如：杭州周末、合租日常" required></label>
        <fieldset class="cover-picker"><legend>封面图标（可选）</legend><div class="cover-presets"><button v-for="cover in LEDGER_COVER_PRESETS" :key="cover" type="button" :class="{ selected: previewCover === cover && (selectedCover === cover || !selectedCover) }" :aria-pressed="previewCover === cover && (selectedCover === cover || !selectedCover)" :aria-label="'选择封面图标 ' + cover" @click="selectedCover = cover"><span>{{ cover }}</span></button></div><p class="cover-preview"><span>封面预览</span><span class="cover-preview-icon" aria-hidden="true">{{ previewCover }}</span></p></fieldset>
      </fieldset>
      <p v-if="createError" class="error" role="alert">{{ createError }}</p>
      <div class="book-modal-actions"><button type="button" class="secondary" :disabled="busy" @click="closeCreate">取消</button><button type="submit" class="primary" :disabled="busy">{{ busy ? '创建中…' : '创建账本' }}</button></div>
    </form>
  </UiModal>

  <UiModal :open="joinOpen" title="加入账本" max-width="440px" :locked="joining" close-label="关闭加入账本" @request-close="closeJoin">
    <p class="muted join-modal-description">粘贴朋友发来的邀请链接，继续后先核对账本，再确认加入。</p>
    <form class="join-modal-form" @submit.prevent="continueJoin">
      <label>邀请链接<input ref="invitationInput" v-model="invitationLink" type="text" inputmode="url" autocomplete="off" spellcheck="false" autofocus placeholder="粘贴完整邀请链接" :aria-invalid="joinError ? 'true' : undefined" :aria-describedby="joinError ? 'join-book-error' : undefined"></label>
      <p v-if="joinError" id="join-book-error" class="error" role="alert">{{ joinError }}</p>
      <div class="book-modal-actions"><button type="button" class="secondary" :disabled="joining" @click="closeJoin">取消</button><button type="submit" class="primary" :disabled="joining">继续</button></div>
    </form>
  </UiModal>
</template>
