<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue';
import type { BookDto, ExpenseDto, ExpensePageDto, FinanceSnapshotDto, MemberDto } from '../../../../packages/contracts/src/index.ts';
import { api } from '../api.ts';
import { categoryNames, describeExpenseInvolvement, money } from '../finance.ts';
import AmountText from './ui/AmountText.vue';
import AppIcon from './ui/AppIcon.vue';
import CategoryBadge from './ui/CategoryBadge.vue';
import EmptyState from './ui/EmptyState.vue';
import MemberAvatar from './ui/MemberAvatar.vue';

const props = defineProps<{
  book: BookDto;
  members: MemberDto[];
  snapshot: FinanceSnapshotDto;
  refreshNumber: number;
}>();

const emit = defineEmits<{
  viewAll: [];
  add: [];
  select: [expenseId: string];
}>();

const rows = ref<ExpenseDto[]>([]);
const loading = ref(true);
const error = ref('');
let sequence = 0;

const path = computed(() => '/books/' + props.book.id + '/expenses?limit=20');
const latest = computed(() => rows.value.filter(row => !row.isVoided).slice(0, 5));
const memberName = (id: string) => props.members.find(member => member.id === id)?.displayName ?? '历史成员';
const involvement = (row: ExpenseDto) => describeExpenseInvolvement(row, props.snapshot.memberId);

function balanceTone(fen: string): 'receivable' | 'payable' | 'settled' {
  const value = BigInt(fen);
  if (value > 0n) return 'receivable';
  if (value < 0n) return 'payable';
  return 'settled';
}

function balanceText(fen: string): string {
  const value = BigInt(fen);
  if (value > 0n) return '应收 ¥' + money(fen);
  if (value < 0n) return '应付 ¥' + money((-value).toString());
  return BigInt(props.snapshot.expenseTotalFen) > 0n ? '已结清' : '净额已平';
}

async function load() {
  const current = ++sequence;
  loading.value = true;
  error.value = '';
  try {
    const result = await api<ExpensePageDto>(path.value);
    if (current === sequence) rows.value = result.items;
  } catch (cause) {
    if (current === sequence) error.value = cause instanceof Error ? cause.message : '无法加载最近开销';
  } finally {
    if (current === sequence) loading.value = false;
  }
}

onMounted(() => void load());
watch([() => props.book.id, () => props.refreshNumber], () => void load());
</script>

<template>
  <div class="overview-columns">
    <section class="panel overview-recent" aria-labelledby="recent-expenses-title">
      <div class="section-title">
        <h2 id="recent-expenses-title">最近开销</h2>
        <button type="button" class="text-button" @click="emit('viewAll')">查看全部 →</button>
      </div>
      <p v-if="error" class="error" role="alert">
        {{ error }}
        <button type="button" class="text-button" @click="load">重新加载</button>
      </p>
      <div v-else-if="loading && !rows.length" class="skeleton-rows">
        <span class="sr-only" role="status">正在读取最近开销…</span>
        <div v-for="n in 4" :key="n" class="skeleton-row">
          <span class="skeleton-block skeleton-avatar" aria-hidden="true"></span>
          <span class="skeleton-block skeleton-line" aria-hidden="true"></span>
          <span class="skeleton-block skeleton-line short" aria-hidden="true"></span>
        </div>
      </div>
      <p v-else-if="loading" class="muted" role="status">正在读取最近开销…</p>
      <ul v-else-if="latest.length" class="overview-expense-list">
        <li v-for="row in latest" :key="row.id">
          <button type="button" class="overview-row-btn" @click="emit('select', row.id)">
            <CategoryBadge :category="row.category" size="sm" />
            <div class="overview-expense-copy">
              <strong>{{ row.note || categoryNames[row.category] }}</strong>
              <span class="overview-expense-byline">
                <time :datetime="row.occurredOn">{{ row.occurredOn }}</time>
                <span v-if="row.note" class="overview-byline-part">{{ categoryNames[row.category] }}</span>
                <span class="overview-byline-part">{{ memberName(row.paidByMemberId) }}垫付<span v-if="row.createdByMemberId !== row.paidByMemberId"> · {{ memberName(row.createdByMemberId) }}录入</span></span>
                <span
                  v-if="involvement(row).kind !== 'voided'"
                  class="expense-involvement-tag"
                  :data-kind="involvement(row).kind"
                  :title="involvement(row).detail || undefined"
                >{{ involvement(row).label }}</span>
              </span>
            </div>
            <AmountText :fen="row.amountFen" size="sm" class="overview-expense-amount" />
          </button>
        </li>
      </ul>
      <EmptyState
        v-else
        icon="book"
        title="还没有共同开销"
        :description="book.isArchived ? '账本已归档，只能查看已有记录。' : '记下第一笔消费后，就能看到每个人的分摊。'"
      >
        <template v-if="!book.isArchived" #action>
          <button type="button" class="primary" @click="emit('add')">
            <AppIcon name="plus" :size="15" />
            <span>记一笔</span>
          </button>
        </template>
      </EmptyState>
    </section>

    <section class="panel overview-members" aria-labelledby="member-balance-title">
      <div class="section-title">
        <h2 id="member-balance-title">成员净额</h2>
      </div>
      <ul class="overview-member-list">
        <li v-for="balance in snapshot.balances" :key="balance.memberId">
          <div class="overview-member-identity">
            <MemberAvatar :name="memberName(balance.memberId)" size="sm" />
            <span class="overview-member-name">
              {{ memberName(balance.memberId) }}
              <span v-if="balance.memberId === snapshot.memberId" class="muted small"> · 你</span>
              <span v-if="members.find(member => member.id === balance.memberId)?.status === 'LEFT'" class="muted small"> · 已退出</span>
            </span>
          </div>
          <strong class="balance-pill tabular-amount" :class="balanceTone(balance.balanceFen)">
            {{ balanceText(balance.balanceFen) }}
          </strong>
        </li>
      </ul>
      <p class="muted small overview-member-footnote">待确认的转账不计入净额。</p>
    </section>
  </div>
</template>
