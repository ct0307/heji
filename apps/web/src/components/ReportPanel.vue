<script setup lang="ts">
import MemberAvatar from './ui/MemberAvatar.vue';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { api } from '../api.ts';
import { categoryNames, DATE_PRESETS, money, resolveDatePresetRange } from '../finance.ts';
import { summarizeBalanceConservation } from '../export-statement.ts';
import type { BookDto, FinanceSnapshotDto, MemberDto, ReportDto } from '../../../../packages/contracts/src/index.ts';

const props = defineProps<{
  book: BookDto;
  bookId: string;
  members: MemberDto[];
  snapshot: FinanceSnapshotDto;
  refreshNumber: number;
}>();

const report = ref<ReportDto | null>(null);
const error = ref('');
const loading = ref(true);
const from = ref('');
const to = ref('');
const activePreset = ref<'this-month' | 'last-month' | 'last-30-days' | 'all' | null>('all');

let sequence = 0;
let applied = { from: '', to: '' };

const periodLabel = computed(() =>
  !report.value?.period.from && !report.value?.period.to
    ? '全部日期'
    : `${report.value?.period.from ?? '最早记录'} 至 ${report.value?.period.to ?? '最新记录'}`,
);
const name = (id: string) => props.members.find((x) => x.id === id)?.displayName ?? '历史成员';
const conservation = computed(() => summarizeBalanceConservation(props.snapshot.balances));
const formatPrintTime = () => new Date().toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
const printedAt = ref(formatPrintTime());
const loadedRefreshNumber = ref<number | null>(null);
const canPrintStatement = computed(() =>
  !loading.value && Boolean(report.value) && !error.value && loadedRefreshNumber.value === props.refreshNumber,
);

const highestShare = computed(() =>
  report.value?.ranking.reduce((highest, item) => {
    const amount = BigInt(item.amountFen);
    return amount > highest ? amount : highest;
  }, 0n) ?? 0n,
);
const highestMemberMetric = computed(() => {
  let highest = 0n;
  for (const member of report.value?.members ?? []) {
    const paid = BigInt(member.paidFen);
    const share = BigInt(member.shareFen);
    if (paid > highest) highest = paid;
    if (share > highest) highest = share;
  }
  return highest;
});
const activeCategories = computed(() => report.value?.categories.filter((item) => BigInt(item.amountFen) > 0n) ?? []);
const activeCategoryCount = computed(() => activeCategories.value.length);
const donutCircumference = 2 * Math.PI * 48;
const donutSegments = computed(() => {
  const total = BigInt(report.value?.expenseTotalFen ?? '0');
  let offset = 0;
  return activeCategories.value.flatMap((item) => {
    const percentage = ratio(item.amountFen, total);
    if (!percentage) return [];
    const length = (donutCircumference * percentage) / 100;
    const segment = {
      category: item.category,
      offset: -offset,
      dash: percentage === 100 ? undefined : `${length} ${donutCircumference}`,
    };
    offset += length;
    return [segment];
  });
});

// 仅将截断且限制在 0–1000 的比例转成 Number，金额始终使用 BigInt。
function ratio(amount: string, total: bigint) {
  const value = BigInt(amount);
  if (total <= 0n || value <= 0n) return 0;
  const tenths = (value * 1000n) / total;
  return Number(tenths > 1000n ? 1000n : tenths) / 10;
}

function selectPreset(preset: NonNullable<typeof activePreset.value>) {
  activePreset.value = preset;
  if (preset === 'all') {
    reset();
    return;
  }
  const range = resolveDatePresetRange(preset);
  from.value = range.from;
  to.value = range.to;
  filter();
}

async function load() {
  const current = ++sequence;
  const targetRefresh = props.refreshNumber;
  loading.value = true;
  error.value = '';
  try {
    const query = new URLSearchParams();
    if (applied.from) query.set('from', applied.from);
    if (applied.to) query.set('to', applied.to);
    const result = await api<ReportDto>('/books/' + props.bookId + '/reports?' + query);
    if (current === sequence) {
      report.value = result;
      loadedRefreshNumber.value = targetRefresh;
    }
  } catch (cause) {
    if (current === sequence) error.value = cause instanceof Error ? cause.message : '无法加载统计';
  } finally {
    if (current === sequence) loading.value = false;
  }
}

function filter() {
  if (from.value && to.value && from.value > to.value) {
    error.value = '开始日期不能晚于结束日期，输入已保留';
    return;
  }
  applied = { from: from.value, to: to.value };
  void load();
}

function reset() {
  activePreset.value = 'all';
  from.value = '';
  to.value = '';
  applied = { from: '', to: '' };
  void load();
}

function onBeforePrint() {
  printedAt.value = formatPrintTime();
}

async function printStatement() {
  if (!canPrintStatement.value) return;
  printedAt.value = formatPrintTime();
  await nextTick();
  if (typeof window !== 'undefined') window.print();
}

onMounted(() => {
  void load();
  if (typeof window !== 'undefined') window.addEventListener('beforeprint', onBeforePrint);
});
onBeforeUnmount(() => {
  if (typeof window !== 'undefined') window.removeEventListener('beforeprint', onBeforePrint);
});
watch(() => props.refreshNumber, () => load());
</script>

<template>
  <header v-if="canPrintStatement" class="panel print-statement-header">
    <h2>{{ book.name }} · 账本对账单</h2>
    <p class="muted small">统计区间：{{ periodLabel }} · 锚定账本财务版本：v{{ snapshot.financialVersion }} · 打印时间：{{ printedAt }}</p>
  </header>
  <p v-else class="panel print-statement-header">请刷新当前统计报表后再打印对账单</p>

  <section class="panel report-period no-print">
    <div class="section-title">
      <h2>查看一段时间的消费</h2>
      <button
        type="button"
        class="secondary report-print-btn no-print"
        :disabled="!canPrintStatement"
        @click="printStatement"
      >
        打印 / 存为 PDF 对账单
      </button>
    </div>
    <div class="report-presets" role="group" aria-label="快捷统计期间">
      <button v-for="preset in DATE_PRESETS" :key="preset.id" type="button" :aria-pressed="activePreset === preset.id" :disabled="loading" @click="selectPreset(preset.id)">
        {{ preset.label }}
      </button>
    </div>
    <form class="period-filters" @submit.prevent="filter">
      <label>统计开始日期<input v-model="from" type="date" @input="activePreset = null"></label>
      <label>统计结束日期<input v-model="to" type="date" @input="activePreset = null"></label>
      <button class="primary" :disabled="loading">查看期间统计</button>
    </form>
    <p class="muted small">按消费日期统计，包含结束当天。余额与结算始终按全部账目计算。</p>
  </section>

  <p v-if="error" class="error no-print" role="alert">
    {{ error }}
    <button class="text-button" @click="load">重新加载统计</button>
  </p>
  <div v-if="loading && !report" class="skeleton-report no-print">
    <span class="sr-only" role="status">正在核对消费统计…</span>
    <div class="skeleton-report-total" aria-hidden="true">
      <span class="skeleton-block skeleton-line short"></span>
      <span class="skeleton-block skeleton-hero"></span>
    </div>
    <div class="skeleton-report-columns" aria-hidden="true">
      <div class="skeleton-report-card">
        <span class="skeleton-block skeleton-line"></span>
        <span class="skeleton-block skeleton-bar"></span>
        <span class="skeleton-block skeleton-bar"></span>
        <span class="skeleton-block skeleton-bar"></span>
      </div>
      <div class="skeleton-report-card">
        <span class="skeleton-block skeleton-line"></span>
        <span class="skeleton-block skeleton-bar"></span>
        <span class="skeleton-block skeleton-bar"></span>
      </div>
    </div>
  </div>
  <p v-else-if="loading" class="muted no-print" role="status">正在核对消费统计…</p>

  <template v-if="report">
    <section class="panel report-total" :class="{ 'no-print': !canPrintStatement }">
      <h2>期间消费报表 · 共同消费合计</h2>
      <p class="report-range">{{ periodLabel }}</p>
      <strong class="hero-number">¥{{ money(report.expenseTotalFen) }}</strong>
      <p class="muted small">只统计每笔支出的当前有效版本。转账和冲正不属于消费。</p>
    </section>

    <div class="finance-columns report-columns" :class="{ 'no-print': !canPrintStatement }">
      <section class="panel report-categories">
        <h2>消费花在哪里</h2>
        <p v-if="report.expenseTotalFen === '0'" class="empty-inline muted">这段时间没有共同消费，可调整日期或录入开销。</p>
        <div class="report-donut-layout">
          <div class="report-donut">
            <svg class="report-donut-svg" viewBox="0 0 120 120" aria-hidden="true">
              <circle class="donut-track" cx="60" cy="60" r="48" stroke-width="11" />
              <circle
                v-for="segment in donutSegments"
                :key="segment.category"
                class="donut-segment"
                :data-category="segment.category"
                cx="60"
                cy="60"
                r="48"
                stroke-width="11"
                :stroke-dasharray="segment.dash"
                :stroke-dashoffset="segment.offset"
                transform="rotate(-90 60 60)"
              />
            </svg>
            <div class="donut-center">
              <template v-if="report.expenseTotalFen !== '0' && activeCategoryCount">
                <strong>{{ activeCategoryCount }} 项分类</strong><span>消费构成</span>
              </template>
              <strong v-else>暂无消费</strong>
            </div>
          </div>
          <ul class="report-category-list">
            <li v-for="item in report.categories" :key="item.category">
              <span class="category-name"><span class="category-dot" :data-category="item.category" aria-hidden="true"></span>{{ categoryNames[item.category] }}</span>
              <strong class="report-category-amount report-amount">¥{{ money(item.amountFen) }}</strong>
              <span class="category-bar" aria-hidden="true"><span class="category-bar-fill" :data-category="item.category" :style="{ width: ratio(item.amountFen, BigInt(report.expenseTotalFen)) + '%' }"></span></span>
              <span class="category-percentage">{{ ratio(item.amountFen, BigInt(report.expenseTotalFen)).toFixed(1) }}%</span>
            </li>
          </ul>
        </div>
      </section>

      <section class="panel report-contributions">
        <h2>谁垫付、谁分摊</h2>
        <ul class="report-members">
          <li v-for="member in report.members" :key="member.memberId">
            <strong class="report-member-name journal-person">
              <MemberAvatar :name="name(member.memberId)" size="xs" />
              {{ name(member.memberId) }}{{ members.find((x) => x.id === member.memberId)?.status === 'LEFT' ? '（已退出）' : '' }}
            </strong>
            <span class="report-metric">
              <span class="report-metric-label">垫付</span>
              <span class="report-amount">¥{{ money(member.paidFen) }}</span>
              <span class="member-bar" aria-hidden="true"><span class="member-bar-fill is-paid" :style="{ width: ratio(member.paidFen, highestMemberMetric) + '%' }"></span></span>
            </span>
            <span class="report-metric">
              <span class="report-metric-label">承担</span>
              <span class="report-amount">¥{{ money(member.shareFen) }}</span>
              <span class="member-bar" aria-hidden="true"><span class="member-bar-fill is-share" :style="{ width: ratio(member.shareFen, highestMemberMetric) + '%' }"></span></span>
            </span>
          </li>
        </ul>
        <p class="muted small">垫付是实际先付的钱，承担是消费分摊；两者都不等于当前净余额。</p>
      </section>
    </div>

    <section class="panel report-ranking" :class="{ 'no-print': !canPrintStatement }">
      <div class="section-title">
        <div>
          <h2>成员期间消费排行</h2>
          <p class="report-range">{{ periodLabel }}</p>
        </div>
        <span class="status-pill">按承担金额</span>
      </div>
      <ol class="consumption-ranking">
        <li v-for="item in report.ranking" :key="item.memberId">
          <span class="rank-bar" aria-hidden="true" :style="{ width: ratio(item.amountFen, highestShare) + '%' }"></span>
          <span class="rank-number">{{ item.rankNo }}</span>
          <span class="rank-name">{{ name(item.memberId) }}<span v-if="members.find((x) => x.id === item.memberId)?.status === 'LEFT'" class="muted small"> · 已退出</span></span>
          <strong class="report-amount">¥{{ money(item.amountFen) }}</strong>
        </li>
      </ol>
      <p class="muted small">相同承担金额保留并列名次，零消费和历史成员一并显示。</p>
    </section>

    <section v-if="canPrintStatement" class="panel print-balance-statement" aria-label="全账本净余额守恒表">
      <div class="section-title">
        <div>
          <h2>全账本净余额守恒表</h2>
          <p class="muted small">锚定账本财务版本：v{{ snapshot.financialVersion }} · 独立于上方消费期间筛选</p>
        </div>
        <span class="status-pill">
          {{ conservation.isConserved ? `守恒校验通过 · 合计：¥${money(conservation.balanceFen)}` : '守恒校验异常：借贷/收付不平衡，请刷新核对' }}
        </span>
      </div>
      <table class="print-balance-table">
        <thead>
          <tr>
            <th scope="col">成员</th>
            <th scope="col">累计垫付</th>
            <th scope="col">累计承担</th>
            <th scope="col">已确认支出</th>
            <th scope="col">已确认收款</th>
            <th scope="col">当前净余额</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in snapshot.balances" :key="row.memberId">
            <td>{{ name(row.memberId) }}{{ members.find((x) => x.id === row.memberId)?.status === 'LEFT' ? '（已退出）' : '' }}</td>
            <td class="tabular-amount">¥{{ money(row.paidFen) }}</td>
            <td class="tabular-amount">¥{{ money(row.shareFen) }}</td>
            <td class="tabular-amount">¥{{ money(row.outgoingFen) }}</td>
            <td class="tabular-amount">¥{{ money(row.incomingFen) }}</td>
            <td class="tabular-amount">¥{{ money(row.balanceFen) }}</td>
          </tr>
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">合计核对（守恒行）</th>
            <td class="tabular-amount">¥{{ money(conservation.paidFen) }}</td>
            <td class="tabular-amount">¥{{ money(conservation.shareFen) }}</td>
            <td class="tabular-amount">¥{{ money(conservation.outgoingFen) }}</td>
            <td class="tabular-amount">¥{{ money(conservation.incomingFen) }}</td>
            <td class="tabular-amount">¥{{ money(conservation.balanceFen) }}</td>
          </tr>
        </tfoot>
      </table>
    </section>
  </template>
</template>
