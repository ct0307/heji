<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api, ClientFault, expireSession } from '../api.ts';
import { setBookTopbar, clearBookTopbar } from '../book-topbar.ts';
import { browserSocket, createRealtimeSync, type SyncState } from '../realtime-client.ts';
import { money, moneyParts } from '../finance.ts';
import type { BookDto, ExpenseDto, MemberDto, FinanceSnapshotDto } from '../../../../packages/contracts/src/index.ts';
import ExpenseModal from '../components/ExpenseModal.vue';
import ExpenseDrawer from '../components/ExpenseDrawer.vue';
import ExpensePanel from '../components/ExpensePanel.vue';
import OverviewPanel from '../components/OverviewPanel.vue';
import SettlementPanel from '../components/SettlementPanel.vue';
import ReportPanel from '../components/ReportPanel.vue';
import MembersPanel from '../components/MembersPanel.vue';
import AppIcon from '../components/ui/AppIcon.vue';
import LedgerCoverIcon from '../components/ui/LedgerCoverIcon.vue';

const route = useRoute();
const router = useRouter();
const book = ref<BookDto | null>(null);
const members = ref<MemberDto[]>([]);
const snapshot = ref<FinanceSnapshotDto | null>(null);
const loading = ref(true);
const error = ref('');
const refreshNumber = ref(0);

const expenseModalOpen = ref(false);
const drawerExpenseId = ref<string | null>(null);
const highlightedExpenseId = ref<string | null>(null);

const syncState = ref<SyncState>('connecting');
let sync: ReturnType<typeof createRealtimeSync> | undefined;
let sequence = 0;

const syncLabel = computed(() =>
  syncState.value === 'live'
    ? '正在接收账本更新 · 每30秒自动核对'
    : syncState.value === 'offline'
      ? '实时连接中断 · 将自动重连并定时核对'
      : syncState.value === 'stopped'
        ? '同步已停止，请重新打开账本或登录'
        : '正在连接账本更新…'
);

const tabs = [
  { id: 'overview', title: '总览' },
  { id: 'expenses', title: '开销明细' },
  { id: 'settlement', title: '结算与确认' },
  { id: 'reports', title: '统计分析' },
  { id: 'members', title: '成员与记录' },
];

const activeTab = computed(() => {
  const tab = String(route.query.tab);
  return tab === 'more' || tabs.some(({ id }) => id === tab) ? tab : 'overview';
});
const isMoreTab = computed(() => ['more', 'reports', 'members'].includes(activeTab.value));
const activeMemberCount = computed(() => members.value.filter(member => member.status === 'ACTIVE').length);
const ownBalance = computed(() => snapshot.value?.balances.find(x => x.memberId === snapshot.value?.memberId)?.balanceFen ?? '0');
const heroAmount = computed(() => {
  const balance = BigInt(ownBalance.value);
  return moneyParts((balance < 0n ? -balance : balance).toString());
});
const hasExpenses = computed(() => BigInt(snapshot.value?.expenseTotalFen ?? '0') > 0n);
const balanceTitle = computed(() =>
  !hasExpenses.value
    ? '暂时没有共同开销'
    : BigInt(ownBalance.value) > 0n
      ? '你当前应收'
      : BigInt(ownBalance.value) < 0n
        ? '你当前应付'
        : '你当前净额已平'
);
const balanceCaption = computed(() => {
  if (!hasExpenses.value) return book.value?.isArchived ? '暂无应收与应付' : '记账后显示应收与应付';
  return snapshot.value?.isSettled ? '账目已平' : '仅已确认转账计入余额';
});

async function load(background = false) {
  const current = ++sequence;
  const id = String(route.params.bookId);
  loading.value = true;
  error.value = '';
  try {
    const result = await Promise.all([
      api<BookDto>('/books/' + id),
      api<MemberDto[]>('/books/' + id + '/members'),
      api<FinanceSnapshotDto>('/books/' + id + '/balances'),
    ]);
    if (current === sequence) {
      [book.value, members.value, snapshot.value] = result;
      refreshNumber.value++;
    }
  } catch (cause) {
    if (current === sequence) {
      if (cause instanceof ClientFault && [401, 404].includes(cause.status)) {
        book.value = null;
        snapshot.value = null;
      }
      error.value = cause instanceof Error ? cause.message : '无法加载账本';
    }
    if (background) throw cause;
  } finally {
    if (current === sequence) loading.value = false;
  }
}

function reload() {
  void load();
}

async function selectTab(tab: string) {
  await router.replace({ query: { ...route.query, tab } });
}

function openAddExpense() {
  if (!book.value || book.value.isArchived) return;
  drawerExpenseId.value = null;
  expenseModalOpen.value = true;
}

function openExpenseDrawer(expenseId: string) {
  expenseModalOpen.value = false;
  drawerExpenseId.value = expenseId;
}

function handleExpenseSaved(expense: ExpenseDto, options?: { keepOpen?: boolean }) {
  if (!options?.keepOpen) expenseModalOpen.value = false;
  highlightedExpenseId.value = expense.id;
  reload();
}

function visibility() {
  sync?.visible(document.visibilityState === 'visible');
}

watch(() => route.params.bookId, id => {
  sync?.stop();
  expenseModalOpen.value = false;
  drawerExpenseId.value = null;
  highlightedExpenseId.value = null;
  book.value = null;
  snapshot.value = null;
  void load();
  sync = createRealtimeSync({
    bookId: String(id),
    connect: () => browserSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`),
    sync: () => load(true),
    state: value => { syncState.value = value; },
    authRequired: () => { expireSession(); void router.replace('/login'); },
    revoked: () => {
      book.value = null;
      snapshot.value = null;
      error.value = '你已不在这个账本中，请返回我的账本。';
    },
  });
  sync.start();
  visibility();
}, { immediate: true });

watch([book, syncState, syncLabel, loading], () => {
  setBookTopbar({
    book: book.value ? { id: book.value.id, name: book.value.name } : null,
    syncState: syncState.value,
    syncLabel: syncLabel.value,
    loading: loading.value,
    onRefresh: reload,
  });
}, { immediate: true });

document.addEventListener('visibilitychange', visibility);

onBeforeUnmount(() => {
  sequence++;
  sync?.stop();
  document.removeEventListener('visibilitychange', visibility);
  clearBookTopbar();
});
</script>

<template>
  <section class="book-workspace">
    <div v-if="loading && !book" class="skeleton-book-workspace">
      <span class="sr-only" role="status">正在核对账本与余额…</span>
      <div class="skeleton-workspace-heading" aria-hidden="true">
        <span class="skeleton-block skeleton-cover"></span>
        <span class="skeleton-block skeleton-title"></span>
      </div>
      <div class="skeleton-workspace-overview" aria-hidden="true">
        <span class="skeleton-block skeleton-balance"></span>
        <span class="skeleton-block skeleton-detail"></span>
        <span class="skeleton-block skeleton-detail"></span>
      </div>
    </div>
    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button class="text-button" @click="reload">重新加载</button>
    </p>
    <template v-if="book && snapshot">
      <header class="page-heading book-heading">
        <div class="book-heading-main">
          <LedgerCoverIcon :book-id="book.id" :name="book.name" size="lg" />
          <div class="book-heading-copy">
            <h1>{{ book.name }}</h1>
            <p class="muted book-meta">{{ activeMemberCount }}位成员 · 人民币<template v-if="book.isArchived"> · 已归档，仅可查看</template></p>
          </div>
        </div>
        <div class="heading-actions">
          <button v-if="!book.isArchived" type="button" class="primary record-expense" @click="openAddExpense">
            <AppIcon name="plus" :size="16" /><span>记一笔</span>
          </button>
        </div>
      </header>

      <nav class="book-tabs" aria-label="账本导航">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          :class="{ active: activeTab === tab.id, 'settlement-tab': tab.id === 'settlement' }"
          :aria-current="activeTab === tab.id ? 'page' : undefined"
          @click="selectTab(tab.id)"
        >
          <span>{{ tab.title }}</span>
          <span v-if="tab.id === 'settlement' && snapshot.pendingCount > 0" class="count-badge">{{ snapshot.pendingCount }}</span>
        </button>
      </nav>

      <nav class="mobile-book-nav" :class="{ 'is-archived': book.isArchived }" aria-label="手机快捷导航">
        <button type="button" :class="{ active: activeTab === 'overview' }" :aria-current="activeTab === 'overview' ? 'page' : undefined" @click="selectTab('overview')">
          <AppIcon name="home" :size="18" /><span>总览</span>
        </button>
        <button type="button" :class="{ active: activeTab === 'expenses' }" :aria-current="activeTab === 'expenses' ? 'page' : undefined" @click="selectTab('expenses')">
          <AppIcon name="book" :size="18" /><span>明细</span>
        </button>
        <button v-if="!book.isArchived" type="button" class="mobile-add-shortcut" aria-label="记一笔开销" @click="openAddExpense">
          <span aria-hidden="true"><AppIcon name="plus" :size="18" /></span><span>记一笔</span>
        </button>
        <button type="button" :class="{ active: activeTab === 'settlement' }" :aria-current="activeTab === 'settlement' ? 'page' : undefined" @click="selectTab('settlement')">
          <AppIcon name="check" :size="18" /><span>结算</span>
          <span v-if="snapshot.pendingCount > 0" class="count-badge">{{ snapshot.pendingCount }}</span>
        </button>
        <button type="button" :class="{ active: isMoreTab }" :aria-current="isMoreTab ? 'page' : undefined" @click="selectTab('more')">
          <AppIcon name="users" :size="18" /><span>更多</span>
        </button>
      </nav>

      <div :key="book.id" class="book-content">
        <div v-if="isMoreTab" class="mobile-more-segmented" role="group" aria-label="统计与成员切换">
          <button
            type="button"
            :class="{ active: activeTab === 'more' || activeTab === 'reports' }"
            :aria-pressed="activeTab === 'more' || activeTab === 'reports'"
            @click="selectTab('reports')"
          >
            统计分析
          </button>
          <button
            type="button"
            :class="{ active: activeTab === 'members' }"
            :aria-pressed="activeTab === 'members'"
            @click="selectTab('members')"
          >
            成员与记录
          </button>
        </div>
        <section v-show="activeTab === 'overview'" class="overview-page">
          <section v-if="activeTab === 'overview'" class="ledger-overview" :class="{ 'has-large-total': snapshot.expenseTotalFen.length > 10 }" aria-label="当前账本概览">
            <div class="personal-balance" :data-direction="BigInt(ownBalance) > 0n ? 'receivable' : BigInt(ownBalance) < 0n ? 'payable' : 'settled'">
              <p class="overview-label">{{ balanceTitle }}</p>
              <strong class="hero-number" :style="{ '--amount-length': heroAmount.integer.length + 4 }"><span class="overview-currency">¥</span><span class="amount-int">{{ heroAmount.integer }}</span><span class="amount-frac">{{ heroAmount.fraction }}</span></strong>
              <span class="small overview-caption">{{ balanceCaption }}</span>
              <button
                v-if="hasExpenses && !snapshot.isSettled && !book.isArchived"
                type="button"
                class="overview-settle-shortcut"
                @click="selectTab('settlement')"
              >
                <span>去结清</span>
                <AppIcon name="chevron-right" :size="15" />
              </button>
            </div>
            <div class="overview-detail">
              <p class="overview-label">共同消费总额</p>
              <strong :style="{ '--amount-length': snapshot.expenseTotalFen.length + 2 }">¥{{ money(snapshot.expenseTotalFen) }}</strong>
              <span class="small muted overview-caption">当前有效开销</span>
            </div>
            <button type="button" class="overview-detail pending-shortcut" @click="selectTab('settlement')">
              <p class="overview-label">待确认收款 <AppIcon name="chevron-right" :size="16" /></p>
              <strong>{{ snapshot.pendingCount }} <span class="small">笔</span></strong>
              <span class="small muted overview-caption">{{ snapshot.pendingCount ? '尚未计入余额' : '暂无待确认收款' }}</span>
            </button>
          </section>
          <OverviewPanel
            :book="book"
            :members="members"
            :snapshot="snapshot"
            :refresh-number="refreshNumber"
            @view-all="selectTab('expenses')"
            @add="openAddExpense"
            @select="openExpenseDrawer"
          />
        </section>

        <section v-show="activeTab === 'expenses'">
          <ExpensePanel
            :book="book"
            :members="members"
            :snapshot="snapshot"
            :refresh-number="refreshNumber"
            :highlighted-expense-id="highlightedExpenseId"
            @select="openExpenseDrawer"
            @add="openAddExpense"
            @highlight-done="highlightedExpenseId = null"
          />
        </section>

        <section v-show="activeTab === 'settlement'">
          <SettlementPanel :book="book" :members="members" :snapshot="snapshot" :refresh-number="refreshNumber" :visible="activeTab === 'settlement'" @changed="reload" />
        </section>

        <section v-show="activeTab === 'reports' || activeTab === 'more'">
          <ReportPanel :book="book" :book-id="book.id" :members="members" :snapshot="snapshot" :refresh-number="refreshNumber" />
        </section>

        <section v-show="activeTab === 'members'">
          <MembersPanel :book="book" :members="members" :snapshot="snapshot" :refresh-number="refreshNumber" @changed="reload" />
        </section>

      </div>

      <ExpenseModal
        :open="expenseModalOpen"
        :book="book"
        :members="members"
        :snapshot="snapshot"
        @close="expenseModalOpen = false"
        @saved="handleExpenseSaved"
      />

      <ExpenseDrawer
        :open="drawerExpenseId !== null"
        :expense-id="drawerExpenseId"
        :book="book"
        :members="members"
        :snapshot="snapshot"
        @close="drawerExpenseId = null"
        @changed="reload"
      />
    </template>
  </section>
</template>

<style scoped>
.book-heading-main {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
  flex: 1;
}

@media (min-width: 701px) {
  .book-heading .record-expense {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .book-workspace .book-tabs {
    display: flex;
    gap: clamp(12px, 3vw, 36px);
    border-bottom: 1px solid var(--line);
    margin: 0 0 20px;
  }

  .book-workspace .book-tabs > button {
    position: relative;
    padding: 0 4px 6px;
    min-height: 46px;
    border: 0;
    background: transparent;
    color: var(--text-secondary);
    font-size: 16px;
    font-weight: 500;
  }

  .book-workspace .book-tabs > button:hover,
  .book-workspace .book-tabs > button.active {
    color: var(--text-primary);
  }

  .book-workspace .book-tabs > button.active { font-weight: 650; }
}
</style>
