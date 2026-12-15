<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import type { BookDto, ExpenseCategory, ExpenseDto, ExpensePageDto, FinanceSnapshotDto, MemberDto } from '../../../../packages/contracts/src/index.ts';
import { api } from '../api.ts';
import { categoryNames, DATE_PRESETS, describeExpenseInvolvement, filterLoadedExpenses, hasActiveLocalFilter, money, resolveDatePresetRange, type DatePresetId, type ExpenseLocalFilter } from '../finance.ts';
import { buildCsvFilename, buildExpensesCsv, downloadCsvFile } from '../export-statement.ts';
import { showToast } from '../toast.ts';
import AmountText from './ui/AmountText.vue';
import AppIcon, { type AppIconName } from './ui/AppIcon.vue';
import CategoryBadge from './ui/CategoryBadge.vue';
import EmptyState from './ui/EmptyState.vue';

const props = defineProps<{
  book: BookDto;
  members: MemberDto[];
  snapshot: FinanceSnapshotDto;
  refreshNumber: number;
  highlightedExpenseId?: string | null;
}>();

const emit = defineEmits<{
  select: [expenseId: string];
  add: [];
  highlightDone: [];
}>();

const CATEGORY_FILTERS: readonly { code: '' | ExpenseCategory; label: string; icon?: AppIconName }[] = [
  { code: '', label: '全部' },
  { code: 'FOOD', label: '餐饮', icon: 'utensils' },
  { code: 'TRANSPORT', label: '交通', icon: 'car' },
  { code: 'HOUSING', label: '住宿 / 合租', icon: 'home' },
  { code: 'OTHER', label: '其他', icon: 'sparkles' },
];

const rows = ref<ExpenseDto[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(true);
const appending = ref(false);
const error = ref('');
const dateFilterError = ref('');
const hasMorePages = ref(false);
const newerAvailable = ref(false);
let sequence = 0;

const categoryFilter = ref<'' | ExpenseCategory>('');
const from = ref('');
const to = ref('');
const dateFilterOpen = ref(false);
const activeDatePreset = ref<DatePresetId | null>('all');
const keyword = ref('');
const payerFilter = ref('');
const onlyMine = ref(false);
const hideVoided = ref(false);
const applied = ref<{ category: '' | ExpenseCategory; from: string; to: string }>({
  category: '',
  from: '',
  to: '',
});
const loadedFilterKey = ref('');
const filterKey = (f: { category: '' | ExpenseCategory; from: string; to: string }) => `${f.category}|${f.from}|${f.to}`;
const canAppendMore = computed(() => Boolean(nextCursor.value) && !loading.value && loadedFilterKey.value === filterKey(applied.value));

const activeHighlightId = ref<string | null>(null);
let highlightTimer: ReturnType<typeof setTimeout> | undefined;

const hasDateFilter = computed(() => Boolean(applied.value.from || applied.value.to));
const dateFilterLabel = computed(() => {
  if (applied.value.from && applied.value.to) return `${applied.value.from} 至 ${applied.value.to}`;
  if (applied.value.from) return `${applied.value.from} 起`;
  if (applied.value.to) return `截至 ${applied.value.to}`;
  return '日期筛选';
});

const memberName = (id: string) => props.members.find(member => member.id === id)?.displayName ?? '历史成员';
const localFilter = computed<ExpenseLocalFilter>(() => ({ keyword: keyword.value, paidByMemberId: payerFilter.value, onlyMine: onlyMine.value, hideVoided: hideVoided.value }));
const hasLocalFilter = computed(() => hasActiveLocalFilter(localFilter.value));
const visibleRows = computed(() => filterLoadedExpenses(rows.value, localFilter.value, { ownMemberId: props.snapshot.memberId, memberName }));
const hasAnyFilter = computed(() => Boolean(applied.value.category || applied.value.from || applied.value.to || hasLocalFilter.value));

const monthKey = (row: ExpenseDto) => row.occurredOn.slice(0, 7);
// 末月判定基于原始 rows 的最后一条，避免本地筛选把残缺月误当作完整月。
const loadedLastMonthKey = computed(() => rows.value.at(-1)?.occurredOn.slice(0, 7));
const monthGroups = computed(() => {
  const groups = new Map<string, { count: number; sumFen: bigint }>();
  for (const row of visibleRows.value) {
    const key = monthKey(row);
    const group = groups.get(key) ?? { count: 0, sumFen: 0n };
    if (!row.isVoided) {
      group.count++;
      group.sumFen += BigInt(row.amountFen);
    }
    groups.set(key, group);
  }
  return groups;
});

function monthHeader(index: number) {
  return index === 0 || visibleRows.value[index - 1]?.occurredOn.slice(0, 7) !== visibleRows.value[index]?.occurredOn.slice(0, 7);
}

function startsDay(index: number) {
  return index === 0 || visibleRows.value[index - 1]?.occurredOn !== visibleRows.value[index]?.occurredOn;
}

function dayLabel(iso: string) {
  const day = new Date(iso + 'T00:00:00Z');
  const weekday = '日一二三四五六'[day.getUTCDay()];
  return (day.getUTCMonth() + 1) + '月' + day.getUTCDate() + '日 周' + weekday;
}

function monthSummary(key: string) {
  const group = monthGroups.value.get(key)!;
  const prefix = hasLocalFilter.value ? '已匹配' : '已加载';
  if (nextCursor.value && key === loadedLastMonthKey.value) {
    return hasLocalFilter.value
      ? `${prefix} ${group.count} 笔有效（该月仍有未加载记录）`
      : `${prefix} ${group.count} 笔有效`;
  }
  return `${prefix} ${group.count} 笔 · 小计 ¥${money(group.sumFen.toString())}`;
}

const involvement = (row: ExpenseDto) => describeExpenseInvolvement(row, props.snapshot.memberId);
const path = computed(() => '/books/' + props.book.id + '/expenses');

async function load(append = false) {
  const current = ++sequence;
  const targetKey = filterKey(applied.value);
  if (append && (!nextCursor.value || loadedFilterKey.value !== targetKey)) return;
  loading.value = true;
  if (append) appending.value = true;
  error.value = '';
  try {
    const params = new URLSearchParams({ limit: '20' });
    if (applied.value.category) params.set('category', applied.value.category);
    if (applied.value.from) params.set('from', applied.value.from);
    if (applied.value.to) params.set('to', applied.value.to);
    if (append && nextCursor.value) params.set('cursor', nextCursor.value);
    const result = await api<ExpensePageDto>(path.value + '?' + params);
    if (current === sequence) {
      rows.value = append ? [...rows.value, ...result.items] : result.items;
      nextCursor.value = result.nextCursor;
      loadedFilterKey.value = targetKey;
      if (append) {
        hasMorePages.value = true;
      } else {
        hasMorePages.value = false;
        newerAvailable.value = false;
      }
    }
  } catch (cause) {
    if (current === sequence) {
      if (!append) {
        rows.value = [];
        nextCursor.value = null;
        loadedFilterKey.value = '';
      }
      error.value = cause instanceof Error ? cause.message : '无法加载明细';
    }
  } finally {
    if (current === sequence) {
      loading.value = false;
      appending.value = false;
    }
  }
}

function selectCategory(code: '' | ExpenseCategory) {
  if (categoryFilter.value === code && applied.value.category === code) return;
  categoryFilter.value = code;
  applied.value = { ...applied.value, category: code };
  void load();
}

function applyDateFilter() {
  if (from.value && to.value && from.value > to.value) {
    dateFilterError.value = '开始日期不能晚于结束日期，输入已保留';
    return;
  }
  dateFilterError.value = '';
  applied.value = { category: categoryFilter.value, from: from.value, to: to.value };
  dateFilterOpen.value = false;
  void load();
}

function selectDatePreset(preset: DatePresetId) {
  activeDatePreset.value = preset;
  const range = resolveDatePresetRange(preset);
  from.value = range.from;
  to.value = range.to;
  applyDateFilter();
}

function resetFilters() {
  categoryFilter.value = '';
  from.value = '';
  to.value = '';
  dateFilterError.value = '';
  applied.value = { category: '', from: '', to: '' };
  dateFilterOpen.value = false;
  keyword.value = '';
  payerFilter.value = '';
  onlyMine.value = false;
  hideVoided.value = false;
  activeDatePreset.value = 'all';
  void load();
}

watch([() => props.highlightedExpenseId, rows], ([targetId, list]) => {
  if (!targetId) {
    activeHighlightId.value = null;
    clearTimeout(highlightTimer);
    return;
  }
  if (list.some(row => row.id === targetId)) {
    activeHighlightId.value = targetId;
    clearTimeout(highlightTimer);
    highlightTimer = setTimeout(() => {
      activeHighlightId.value = null;
      emit('highlightDone');
    }, 1200);
  }
});

onMounted(() => void load());
watch(() => props.refreshNumber, () => {
  if (hasMorePages.value || appending.value) newerAvailable.value = true;
  else void load();
});

onBeforeUnmount(() => {
  clearTimeout(highlightTimer);
});

function exportCsv() {
  if (!rows.value.length || loading.value) return;
  const now = new Date();
  const csv = buildExpensesCsv({
    bookName: props.book.name,
    members: props.members,
    rows: rows.value,
    filter: applied.value,
    hasMore: Boolean(nextCursor.value),
    exportedAt: now,
  });
  downloadCsvFile(buildCsvFilename(props.book.name, now), csv);
  showToast(
    nextCursor.value
      ? `已导出当前已加载 ${rows.value.length} 笔（仍有未加载分页，详见表头提示）`
      : `已导出 ${rows.value.length} 笔开销 CSV`,
  );
}
</script>

<template>
  <section class="panel expense-list" aria-labelledby="expense-list-title">
    <div class="section-title">
      <h2 id="expense-list-title">共同开销</h2>
      <div class="section-actions no-print">
        <button v-if="hasAnyFilter" type="button" class="text-button" @click="resetFilters">清除筛选</button>
        <button
          v-if="rows.length"
          type="button"
          class="secondary expense-export-btn"
          :disabled="loading"
          @click="exportCsv"
        >
          导出 CSV
        </button>
      </div>
    </div>

    <div class="expense-filter-bar" role="region" aria-label="筛选明细">
      <!-- 本地筛选在 DOM 首位、视觉末行，保持 date-filter-toggle → 明细行 的 Tab 焦点顺序。 -->
      <div class="expense-local-filters" role="group" aria-label="本地即时筛选">
        <input v-model="keyword" type="search" placeholder="搜索用途、分类或垫付人" aria-label="搜索已加载明细">
        <select v-model="payerFilter" aria-label="按垫付人筛选">
          <option value="">全部垫付人</option>
          <option v-for="m in members" :key="m.id" :value="m.id">{{ m.displayName }}{{ m.status === 'LEFT' ? '（已退出）' : '' }}</option>
        </select>
        <button type="button" class="filter-pill" :aria-pressed="onlyMine" @click="onlyMine = !onlyMine">只看与我相关</button>
        <button type="button" class="filter-pill" :aria-pressed="hideVoided" @click="hideVoided = !hideVoided">隐藏已作废</button>
      </div>
      <div class="expense-category-filter-pills" role="group" aria-label="按分类筛选">
        <button
          v-for="item in CATEGORY_FILTERS"
          :key="item.code || 'ALL'"
          type="button"
          class="filter-pill"
          :class="{ active: categoryFilter === item.code }"
          :aria-pressed="categoryFilter === item.code"
          @click="selectCategory(item.code)"
        >
          <AppIcon v-if="item.icon" :name="item.icon" :size="14" />
          <span>{{ item.label }}</span>
        </button>
      </div>

      <button
        type="button"
        class="filter-pill date-filter-toggle"
        :class="{ active: hasDateFilter || dateFilterOpen }"
        :aria-expanded="dateFilterOpen"
        @click="dateFilterOpen = !dateFilterOpen"
      >
        <AppIcon name="calendar" :size="14" />
        <span>{{ dateFilterLabel }}</span>
        <AppIcon name="chevron-down" :size="14" :class="{ 'is-rotated': dateFilterOpen }" />
      </button>
    </div>

    <form v-if="dateFilterOpen" class="expense-date-panel" @submit.prevent="applyDateFilter">
      <div class="expense-date-presets" role="group" aria-label="快捷明细日期">
        <button v-for="preset in DATE_PRESETS" :key="preset.id" type="button" class="filter-pill" :aria-pressed="activeDatePreset === preset.id" @click="selectDatePreset(preset.id)">{{ preset.label }}</button>
      </div>
      <label class="date-filter-field">
        <span>开始日期</span>
        <input v-model="from" type="date" aria-label="开始日期" @input="activeDatePreset = null">
      </label>
      <label class="date-filter-field">
        <span>结束日期</span>
        <input v-model="to" type="date" aria-label="结束日期" @input="activeDatePreset = null">
      </label>
      <div class="date-filter-actions">
        <button type="submit" class="primary" :disabled="loading">应用日期</button>
        <button v-if="from || to" type="button" class="secondary" @click="from = ''; to = ''; applyDateFilter()">清空</button>
      </div>
      <p v-if="dateFilterError" class="error date-filter-error" role="alert">{{ dateFilterError }}</p>
    </form>

    <p v-if="error" class="error" role="alert">
      {{ error }}
      <button type="button" class="text-button" @click="load()">重新加载明细</button>
    </p>
    <p v-if="newerAvailable" class="refresh-notice" role="status">
      账本可能有更新，当前阅读位置已保留。
      <button class="text-button" type="button" @click="load()">读取最新明细</button>
    </p>

    <p v-if="hasLocalFilter && nextCursor" class="notice expense-local-filter-notice" role="status">
      当前筛选仅作用于已加载的 {{ rows.length }} 笔（命中 {{ visibleRows.length }} 笔），仍有未加载历史记录，可点击底部「加载更多」扩大范围。
    </p>

    <div v-if="loading && !rows.length" class="skeleton-rows">
      <span class="sr-only" role="status">正在读取开销…</span>
      <div v-for="n in 5" :key="n" class="skeleton-row">
        <span class="skeleton-block skeleton-line" aria-hidden="true"></span>
        <span class="skeleton-block skeleton-amount" aria-hidden="true"></span>
      </div>
    </div>

    <EmptyState
      v-else-if="!error && !rows.length"
      icon="book"
      :title="hasAnyFilter ? '当前筛选下没有开销' : '还没有共同开销'"
      :description="hasAnyFilter ? '可调整分类或日期后再次筛选。' : '先记一笔晚餐、车费或房租，余额会随实际分摊生成。'"
    >
      <template #action>
        <button v-if="hasAnyFilter" type="button" class="secondary" @click="resetFilters">查看全部开销</button>
        <button v-else-if="!book.isArchived" type="button" class="primary" @click="emit('add')">
          <AppIcon name="plus" :size="15" />
          <span>记一笔</span>
        </button>
      </template>
    </EmptyState>

    <EmptyState
      v-else-if="!error && !visibleRows.length"
      icon="book"
      title="当前本地筛选没有匹配的开销"
      description="仅在已加载记录中筛选，可放宽条件或清除筛选"
    >
      <template #action>
        <button type="button" class="secondary" @click="resetFilters">清除筛选</button>
      </template>
    </EmptyState>

    <ul v-else-if="visibleRows.length" class="expense-rows">
      <li
        v-for="(row, index) in visibleRows"
        :key="row.id"
        :class="{
          'has-month-header': monthHeader(index),
          'is-newly-saved': activeHighlightId === row.id,
        }"
      >
        <div v-if="monthHeader(index)" class="expense-month-header">
          <strong>{{ row.occurredOn.slice(0, 4) }}年{{ row.occurredOn.slice(5, 7) }}月</strong>
          <span>{{ monthSummary(monthKey(row)) }}</span>
        </div>

        <time
          v-if="startsDay(index)"
          class="expense-day-header"
          :datetime="row.occurredOn"
          aria-hidden="true"
        >{{ dayLabel(row.occurredOn) }}</time>

        <button
          type="button"
          class="expense-row-trigger"
          @click="emit('select', row.id)"
        >
          <CategoryBadge :category="row.category" size="sm" />
          <div class="expense-description">
            <strong>{{ row.note || categoryNames[row.category] }}</strong>
            <p class="expense-byline">
              <time class="expense-date" :datetime="row.occurredOn">{{ row.occurredOn }}</time>
              <span v-if="row.note" class="expense-category">{{ categoryNames[row.category] }}</span>
              <span>{{ memberName(row.paidByMemberId) }}垫付<span v-if="row.createdByMemberId !== row.paidByMemberId"> · {{ memberName(row.createdByMemberId) }}录入</span></span>
              <span
                v-if="involvement(row).kind !== 'voided'"
                class="expense-involvement-tag"
                :data-kind="involvement(row).kind"
                :title="involvement(row).detail || undefined"
              >{{ involvement(row).label }}</span>
              <span v-if="row.isVoided" class="status-pill is-archived">已作废</span>
            </p>
          </div>
          <AmountText :fen="row.amountFen" size="md" class="row-amount" :class="{ voided: row.isVoided }" />
        </button>
      </li>
    </ul>

    <button v-if="nextCursor" type="button" class="secondary full expense-load-more" :disabled="!canAppendMore" @click="load(true)">
      {{ loading ? '正在加载…' : '加载更多' }}
    </button>
  </section>
</template>
