<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import type { BookDto, ExpenseCategory, ExpenseDto, FinanceSnapshotDto, MemberDto, ShareDto, SplitMode } from '../../../../packages/contracts/src/index.ts';
import { parsePercentBp, parseWeightScaled, parseYuan, splitByPercentages, splitByWeights, splitEqual, splitEqualPercentages } from '../../../../packages/domain/src/ledger.ts';
import { api } from '../api.ts';
import { categoryNames, createIntent, money, shareYuan, today } from '../finance.ts';
import { showToast } from '../toast.ts';
import AmountText from './ui/AmountText.vue';
import AppIcon, { type AppIconName } from './ui/AppIcon.vue';
import MemberAvatar from './ui/MemberAvatar.vue';
import UiModal from './ui/UiModal.vue';

const props = defineProps<{
  open: boolean;
  book: BookDto;
  members: MemberDto[];
  snapshot: FinanceSnapshotDto;
}>();

const emit = defineEmits<{
  close: [];
  saved: [expense: ExpenseDto, options?: { keepOpen?: boolean }];
}>();

const CATEGORY_OPTIONS: readonly { code: ExpenseCategory; label: string; icon: AppIconName }[] = [
  { code: 'FOOD', label: '餐饮', icon: 'utensils' },
  { code: 'TRANSPORT', label: '交通', icon: 'car' },
  { code: 'HOUSING', label: '住宿 / 合租', icon: 'home' },
  { code: 'OTHER', label: '其他', icon: 'sparkles' },
];

const amountInput = ref<HTMLInputElement | null>(null);
const dateInput = ref<HTMLInputElement | null>(null);

type InputSplitMode = 'EQUAL' | 'WEIGHT' | 'PERCENT' | 'EXACT';

const amount = ref('');
const note = ref('');
const category = ref<ExpenseCategory>('FOOD');
const paidBy = ref('');
const splitMode = ref<InputSplitMode>('EQUAL');
const participants = ref<string[]>([]);
const exact = ref<Record<string, string>>({});
const weights = ref<Record<string, string>>({});
const percents = ref<Record<string, string>>({});
const date = ref(today());
const splitExpanded = ref(false);
const busy = ref(false);
const error = ref('');
const hint = ref('');
const confirmDiscard = ref(false);
const validationFlash = ref(false);

const intent = createIntent();
let flashTimer: ReturnType<typeof setTimeout> | undefined;
let hintTimer: ReturnType<typeof setTimeout> | undefined;
let openGeneration = 0;
let defaultDate = today();
let defaultCategory: ExpenseCategory = 'FOOD';
let defaultParticipants: string[] = [];

const activeMembers = computed(() => props.members.filter(member => member.status === 'ACTIVE'));
const activeMemberIds = computed(() => new Set(activeMembers.value.map(member => member.id)));
const staleSelectionError = computed(() => {
  if (paidBy.value && !activeMemberIds.value.has(paidBy.value)) {
    return '所选付款人已退出账本，请重新选择垫付成员';
  }
  if (participants.value.some(id => !activeMemberIds.value.has(id))) {
    return '部分已选分摊成员已退出账本，请重新调整参与成员';
  }
  return '';
});
const memberName = (id: string) => props.members.find(member => member.id === id)?.displayName ?? '历史成员';
const recorderName = computed(() => memberName(props.snapshot.memberId));

function resetForm(preserve?: { date: string; category: ExpenseCategory }) {
  defaultDate = preserve?.date || today();
  defaultCategory = preserve?.category ?? 'FOOD';
  defaultParticipants = activeMembers.value.map(member => member.id);
  amount.value = '';
  note.value = '';
  category.value = defaultCategory;
  paidBy.value = props.snapshot.memberId;
  splitMode.value = 'EQUAL';
  participants.value = [...defaultParticipants];
  exact.value = {};
  weights.value = {};
  percents.value = {};
  date.value = defaultDate;
  splitExpanded.value = false;
  error.value = '';
  hint.value = '';
  confirmDiscard.value = false;
  validationFlash.value = false;
  intent.reset();
}

watch(() => props.open, (isOpen) => {
  openGeneration++;
  if (!isOpen) {
    confirmDiscard.value = false;
    clearTimeout(flashTimer);
    clearTimeout(hintTimer);
    return;
  }
  resetForm();
  void nextTick(() => amountInput.value?.focus());
}, { immediate: true });

onBeforeUnmount(() => {
  openGeneration++;
  clearTimeout(flashTimer);
  clearTimeout(hintTimer);
});

const isDirty = computed(() => {
  if (amount.value.trim() !== '' || note.value.trim() !== '') return true;
  if (category.value !== defaultCategory || paidBy.value !== props.snapshot.memberId) return true;
  if (splitMode.value !== 'EQUAL' || date.value !== defaultDate) return true;
  if (Object.values(exact.value).some(value => value.trim() !== '')) return true;
  if (Object.values(weights.value).some(value => value.trim() !== '')) return true;
  if (Object.values(percents.value).some(value => value.trim() !== '')) return true;
  const currentSet = [...participants.value].sort().join(',');
  const defaultSet = [...defaultParticipants].sort().join(',');
  return currentSet !== defaultSet;
});

function onAmountInput(event: Event) {
  const target = event.target as HTMLInputElement;
  amount.value = target.value;
  error.value = '';
  confirmDiscard.value = false;
}

function onExactInput(memberId: string, event: Event) {
  const target = event.target as HTMLInputElement;
  exact.value = { ...exact.value, [memberId]: target.value };
  error.value = '';
  confirmDiscard.value = false;
}

function onWeightInput(memberId: string, event: Event) {
  const target = event.target as HTMLInputElement;
  weights.value = { ...weights.value, [memberId]: target.value };
  error.value = '';
  confirmDiscard.value = false;
}

function onPercentInput(memberId: string, event: Event) {
  const target = event.target as HTMLInputElement;
  percents.value = { ...percents.value, [memberId]: target.value };
  error.value = '';
  confirmDiscard.value = false;
}

function formatBpText(bp: bigint): string {
  return `${bp / 100n}.${String(bp % 100n).padStart(2, '0')}`;
}

const preview = computed<{
  shares: ShareDto[];
  difference: bigint;
  percentDifferenceBp: bigint;
  issue: string;
  totalFen: bigint | null;
}>(() => {
  if (!amount.value.trim()) {
    return { shares: [], difference: 0n, percentDifferenceBp: 0n, issue: '输入金额后自动计算分摊明细', totalFen: null };
  }
  try {
    const total = parseYuan(amount.value);
    if (!participants.value.length) {
      return { shares: [], difference: total, percentDifferenceBp: 0n, issue: '请至少选择一位分摊成员', totalFen: total };
    }
    if (splitMode.value === 'EQUAL') {
      const shares = splitEqual(total, participants.value).map(share => ({
        memberId: share.memberId,
        amountFen: share.amountFen.toString(),
      }));
      return { shares, difference: 0n, percentDifferenceBp: 0n, issue: '', totalFen: total };
    }
    if (splitMode.value === 'WEIGHT') {
      const entries = participants.value.map(memberId => ({
        memberId,
        weight: weights.value[memberId]?.trim() || '0',
      }));
      const shares = splitByWeights(total, entries).map(share => ({
        memberId: share.memberId,
        amountFen: share.amountFen.toString(),
      }));
      return { shares, difference: 0n, percentDifferenceBp: 0n, issue: '', totalFen: total };
    }
    if (splitMode.value === 'PERCENT') {
      const entries = participants.value.map(memberId => ({
        memberId,
        percent: percents.value[memberId]?.trim() || '0',
      }));
      const sumBp = entries.reduce((sum, item) => sum + parsePercentBp(item.percent), 0n);
      const percentDifferenceBp = 10000n - sumBp;
      if (percentDifferenceBp !== 0n) {
        return { shares: [], difference: 0n, percentDifferenceBp, issue: '', totalFen: total };
      }
      const shares = splitByPercentages(total, entries).map(share => ({
        memberId: share.memberId,
        amountFen: share.amountFen.toString(),
      }));
      return { shares, difference: 0n, percentDifferenceBp: 0n, issue: '', totalFen: total };
    }
    const shares = participants.value.map(memberId => ({
      memberId,
      amountFen: shareYuan(exact.value[memberId]?.trim() || '0'),
    }));
    const assigned = shares.reduce((sum, item) => sum + BigInt(item.amountFen), 0n);
    return { shares, difference: total - assigned, percentDifferenceBp: 0n, issue: '', totalFen: total };
  } catch (cause) {
    return {
      shares: [],
      difference: 0n,
      percentDifferenceBp: 0n,
      issue: cause instanceof Error ? cause.message : '金额无效',
      totalFen: null,
    };
  }
});

const canSubmit = computed(() => {
  if (busy.value || props.book.isArchived) return false;
  if (staleSelectionError.value) return false;
  if (!preview.value.totalFen || preview.value.totalFen <= 0n) return false;
  if (preview.value.issue || preview.value.difference !== 0n || preview.value.percentDifferenceBp !== 0n) return false;
  return Boolean(date.value);
});

const splitSummaryText = computed(() => {
  if (staleSelectionError.value) return staleSelectionError.value;
  if (!amount.value.trim()) return '输入金额后自动计算分摊明细';
  if (preview.value.issue) return preview.value.issue;
  if (!preview.value.totalFen || preview.value.totalFen <= 0n) return '请输入大于 0 的金额';
  if (splitMode.value === 'EXACT') {
    if (preview.value.difference === 0n) return `${participants.value.length}人指定分摊 · 已全部分配`;
    const abs = preview.value.difference < 0n ? -preview.value.difference : preview.value.difference;
    return preview.value.difference > 0n
      ? `指定分摊还差 ¥${money(abs.toString())}`
      : `指定分摊超出 ¥${money(abs.toString())}`;
  }
  if (splitMode.value === 'PERCENT') {
    if (preview.value.percentDifferenceBp === 0n) return `${participants.value.length}人按百分比分摊 · 合计 100.00%`;
    const abs = preview.value.percentDifferenceBp < 0n ? -preview.value.percentDifferenceBp : preview.value.percentDifferenceBp;
    return preview.value.percentDifferenceBp > 0n
      ? `百分比还差 ${formatBpText(abs)}%`
      : `百分比超出 ${formatBpText(abs)}%`;
  }
  if (splitMode.value === 'WEIGHT') {
    const totalWeight = participants.value.reduce(
      (sum, id) => sum + parseWeightScaled(weights.value[id]?.trim() || '0'),
      0n,
    );
    const whole = totalWeight / 1000n;
    const frac = String(totalWeight % 1000n).padStart(3, '0').replace(/0+$/, '');
    return `${participants.value.length}人按份数分摊 · 共 ${frac ? `${whole}.${frac}` : whole} 份`;
  }
  if (participants.value.length === 1) {
    const onlyId = participants.value[0]!;
    if (onlyId === paidBy.value) return `${memberName(onlyId)} 垫付并独自承担 ¥${money(preview.value.totalFen.toString())}`;
    return `${memberName(paidBy.value)} 垫付，由 ${memberName(onlyId)} 承担 ¥${money(preview.value.totalFen.toString())}`;
  }
  const amounts = new Set(preview.value.shares.map(item => item.amountFen));
  const first = preview.value.shares[0]?.amountFen ?? '0';
  if (amounts.size === 1) {
    return `${participants.value.length}人平摊，每人 ¥${money(first)}`;
  }
  const minFen = preview.value.shares.reduce((min, item) => BigInt(item.amountFen) < min ? BigInt(item.amountFen) : min, BigInt(first));
  const maxFen = preview.value.shares.reduce((max, item) => BigInt(item.amountFen) > max ? BigInt(item.amountFen) : max, BigInt(first));
  return `${participants.value.length}人平摊，每人 ¥${money(minFen.toString())}–¥${money(maxFen.toString())}`;
});

const shareFenById = computed(() => {
  const map = new Map<string, string>();
  for (const share of preview.value.shares) map.set(share.memberId, share.amountFen);
  return map;
});

const datePillLabel = computed(() => {
  if (!date.value) return '选择日期';
  const parts = date.value.split('-');
  if (parts.length !== 3) return date.value;
  const month = Number(parts[1]);
  const day = Number(parts[2]);
  if (date.value === today()) return `今天 · ${month}月${day}日`;
  return `${parts[0]}年${month}月${day}日`;
});

function showTempHint(message: string) {
  hint.value = message;
  clearTimeout(hintTimer);
  hintTimer = setTimeout(() => { hint.value = ''; }, 2400);
}

function toggleParticipant(memberId: string) {
  if (busy.value) return;
  const exists = participants.value.includes(memberId);
  if (exists) {
    if (participants.value.length <= 1) {
      showTempHint('至少需要保留 1 位分摊成员');
      return;
    }
    participants.value = participants.value.filter(id => id !== memberId);
  } else {
    participants.value = [...participants.value, memberId];
    if (splitMode.value === 'WEIGHT' && weights.value[memberId] === undefined) {
      weights.value = { ...weights.value, [memberId]: '1' };
    } else if (splitMode.value === 'PERCENT' && percents.value[memberId] === undefined) {
      percents.value = { ...percents.value, [memberId]: '0' };
    }
  }
  error.value = '';
}

function selectAllParticipants() {
  participants.value = activeMembers.value.map(member => member.id);
  if (splitMode.value === 'WEIGHT') {
    const nextWeights = { ...weights.value };
    for (const id of participants.value) if (nextWeights[id] === undefined) nextWeights[id] = '1';
    weights.value = nextWeights;
  } else if (splitMode.value === 'PERCENT') {
    const nextPercents = { ...percents.value };
    for (const id of participants.value) if (nextPercents[id] === undefined) nextPercents[id] = '0';
    percents.value = nextPercents;
  }
}

function selectOnlySelf() {
  const selfId = activeMembers.value.some(m => m.id === props.snapshot.memberId)
    ? props.snapshot.memberId
    : activeMembers.value[0]?.id;
  if (selfId) participants.value = [selfId];
}

function switchSplitMode(mode: InputSplitMode) {
  if (splitMode.value === mode) return;
  if (mode === 'EXACT' && preview.value.shares.length) {
    const nextExact: Record<string, string> = { ...exact.value };
    for (const share of preview.value.shares) {
      if (!nextExact[share.memberId]) nextExact[share.memberId] = money(share.amountFen);
    }
    exact.value = nextExact;
  } else if (mode === 'WEIGHT') {
    const nextWeights: Record<string, string> = { ...weights.value };
    for (const memberId of participants.value) {
      if (nextWeights[memberId] === undefined) nextWeights[memberId] = '1';
    }
    weights.value = nextWeights;
  } else if (mode === 'PERCENT') {
    const hasAnyInitialized = participants.value.some(id => percents.value[id] !== undefined);
    if (!hasAnyInitialized && participants.value.length) {
      const defaults = splitEqualPercentages(participants.value);
      const nextPercents: Record<string, string> = { ...percents.value };
      for (const item of defaults) nextPercents[item.memberId] = item.percent;
      percents.value = nextPercents;
    } else {
      const nextPercents: Record<string, string> = { ...percents.value };
      for (const id of participants.value) if (nextPercents[id] === undefined) nextPercents[id] = '0';
      percents.value = nextPercents;
    }
  }
  splitMode.value = mode;
}

function fillRemainder() {
  if (!participants.value.length) return;
  if (splitMode.value === 'EXACT' && preview.value.difference > 0n) {
    const targetId = participants.value[participants.value.length - 1]!;
    const currentFen = BigInt(shareYuan(exact.value[targetId]?.trim() || '0'));
    exact.value = { ...exact.value, [targetId]: money((currentFen + preview.value.difference).toString()) };
  } else if (splitMode.value === 'PERCENT' && preview.value.percentDifferenceBp > 0n) {
    const targetId = participants.value[participants.value.length - 1]!;
    const currentBp = parsePercentBp(percents.value[targetId]?.trim() || '0');
    const nextBp = currentBp + preview.value.percentDifferenceBp;
    if (nextBp <= 10000n) {
      percents.value = { ...percents.value, [targetId]: formatBpText(nextBp) };
    }
  }
}

function openDatePicker() {
  const input = dateInput.value;
  if (!input) return;
  if (typeof window !== 'undefined' && window.matchMedia?.('(pointer: fine)').matches && typeof input.showPicker === 'function') {
    try {
      input.showPicker();
    } catch {
      input.focus();
    }
  }
}

function triggerValidationFlash(message: string) {
  error.value = message;
  validationFlash.value = false;
  const gen = openGeneration;
  void nextTick(() => {
    if (gen !== openGeneration || !props.open) return;
    validationFlash.value = true;
    clearTimeout(flashTimer);
    flashTimer = setTimeout(() => {
      if (gen === openGeneration) validationFlash.value = false;
    }, 500);
  });
}

function handleRequestClose() {
  if (busy.value) return;
  if (!isDirty.value) {
    emit('close');
    return;
  }
  confirmDiscard.value = true;
}

function discardAndClose() {
  if (busy.value) return;
  confirmDiscard.value = false;
  emit('close');
}

function handleKeydown(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
    event.preventDefault();
    void submit();
  }
}

async function submit(keepOpen = false) {
  if (busy.value || props.book.isArchived) return;
  if (staleSelectionError.value) {
    triggerValidationFlash(staleSelectionError.value);
    return;
  }
  if (!amount.value.trim()) {
    triggerValidationFlash('请先输入金额');
    amountInput.value?.focus();
    return;
  }
  if (preview.value.issue) {
    triggerValidationFlash(preview.value.issue);
    return;
  }
  if (preview.value.difference !== 0n || preview.value.percentDifferenceBp !== 0n) {
    splitExpanded.value = true;
    triggerValidationFlash(splitMode.value === 'PERCENT' ? '成员百分比合计须等于 100.00%' : '指定分摊合计须等于支出金额');
    return;
  }
  if (!date.value) {
    triggerValidationFlash('请选择发生日期');
    return;
  }

  busy.value = true;
  error.value = '';
  confirmDiscard.value = false;
  const keptDate = date.value;
  const keptCategory = category.value;
  const currentGen = openGeneration;
  try {
    const amountFen = parseYuan(amount.value).toString();
    const payloadSplitMode: SplitMode = splitMode.value === 'EQUAL' ? 'EQUAL' : 'EXACT';
    const body: Record<string, unknown> = {
      paidByMemberId: paidBy.value,
      amountFen,
      splitMode: payloadSplitMode,
      ...(payloadSplitMode === 'EQUAL'
        ? { participantMemberIds: [...participants.value].sort() }
        : { shares: preview.value.shares }),
      category: category.value,
      occurredOn: date.value,
      note: note.value,
    };
    const target = `/books/${props.book.id}/expenses`;
    const created = await api<ExpenseDto>(target, 'POST', body, intent.headers(target, body));
    intent.reset();
    const label = created.note.trim() || categoryNames[created.category] || '共同开销';
    showToast(keepOpen ? `✓ 已记下「${label}」¥${money(created.amountFen)}，可继续记下一笔` : `✓ 已记下「${label}」¥${money(created.amountFen)}`);
    emit('saved', created, { keepOpen });
    if (keepOpen && currentGen === openGeneration && props.open) {
      resetForm({ date: keptDate, category: keptCategory });
      await nextTick();
      if (currentGen === openGeneration && props.open) amountInput.value?.focus();
    }
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '保存失败，已保留当前输入';
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <UiModal
    :open="open"
    title="记一笔"
    max-width="460px"
    :mobile-sheet="true"
    :locked="busy"
    close-label="关闭记一笔弹窗"
    @request-close="handleRequestClose"
  >
    <form class="expense-modal-form" novalidate @submit.prevent="submit(false)" @keydown="handleKeydown">
      <fieldset class="expense-modal-fields" :disabled="busy || book.isArchived">
        <legend class="sr-only">新建开销表单</legend>

        <div class="expense-hero-block" :class="{ 'is-flash': validationFlash && !amount.trim() }">
          <label class="expense-amount-wrap">
            <span class="sr-only">开销金额（元）</span>
            <span class="expense-currency" aria-hidden="true">¥</span>
            <input
              ref="amountInput"
              :value="amount"
              class="expense-hero-input tabular-amount"
              type="text"
              inputmode="decimal"
              autocomplete="off"
              autofocus
              placeholder="0.00"
              aria-label="开销金额（元）"
              @input="onAmountInput"
            >
          </label>
          <input
            v-model="note"
            class="expense-note-input"
            type="text"
            maxlength="1000"
            aria-label="用途"
            placeholder="记下用途，比如：晚饭火锅、打车回家"
          >
        </div>

        <div class="expense-block" role="group" aria-label="消费分类">
          <div class="expense-category-pills">
            <button
              v-for="item in CATEGORY_OPTIONS"
              :key="item.code"
              type="button"
              class="category-pill"
              :data-category="item.code"
              :class="{ active: category === item.code }"
              :aria-pressed="category === item.code"
              @click="category = item.code"
            >
              <AppIcon :name="item.icon" :size="15" />
              <span>{{ item.label }}</span>
            </button>
          </div>
        </div>

        <div class="expense-block" role="group" aria-label="谁先垫付">
          <div class="expense-block-head">
            <span class="expense-block-label">谁先垫付？</span>
          </div>
          <div class="member-chip-list" :class="{ 'is-scrollable': activeMembers.length > 8 }">
            <button
              v-for="member in activeMembers"
              :key="member.id"
              type="button"
              class="member-chip"
              :class="{ active: paidBy === member.id }"
              :aria-pressed="paidBy === member.id"
              @click="paidBy = member.id"
            >
              <MemberAvatar :name="member.displayName" size="xs" />
              <span>{{ member.displayName }}</span>
            </button>
          </div>
        </div>

        <div class="expense-block" role="group" aria-label="谁参与分摊">
          <div class="expense-block-head">
            <span class="expense-block-label">
              谁参与分摊？
              <span class="mode-tag">{{ splitMode === 'EQUAL' ? '均分' : splitMode === 'WEIGHT' ? '按份数' : splitMode === 'PERCENT' ? '按百分比' : '指定金额' }}</span>
            </span>
            <div class="expense-block-tools">
              <template v-if="activeMembers.length >= 2">
                <button type="button" class="mini-link" @click="selectAllParticipants">全选</button>
                <button type="button" class="mini-link" @click="selectOnlySelf">仅自己</button>
              </template>
              <button
                type="button"
                class="split-toggle-btn"
                :aria-expanded="splitExpanded"
                @click="splitExpanded = !splitExpanded"
              >
                <span>调整分摊</span>
                <AppIcon name="chevron-down" :size="14" :class="{ 'is-rotated': splitExpanded }" />
              </button>
            </div>
          </div>

          <div class="member-chip-list" :class="{ 'is-scrollable': activeMembers.length > 8 }">
            <button
              v-for="member in activeMembers"
              :key="member.id"
              type="button"
              class="member-chip"
              :class="{ active: participants.includes(member.id) }"
              :aria-pressed="participants.includes(member.id)"
              @click="toggleParticipant(member.id)"
            >
              <MemberAvatar :name="member.displayName" size="xs" />
              <span>{{ member.displayName }}</span>
              <AppIcon v-if="participants.includes(member.id)" name="check" :size="13" />
            </button>
          </div>

          <p v-if="hint" class="expense-inline-hint" role="status">{{ hint }}</p>

          <div class="expense-preview-strip" :class="{ 'is-error': Boolean(staleSelectionError) || (Boolean(amount.trim()) && Boolean(preview.issue)) || ((preview.difference !== 0n || preview.percentDifferenceBp !== 0n) && preview.totalFen !== null) }" role="status">
            <span>{{ splitSummaryText }}</span>
            <button
              v-if="((splitMode === 'EXACT' && preview.difference > 0n) || (splitMode === 'PERCENT' && preview.percentDifferenceBp > 0n)) && participants.length"
              type="button"
              class="mini-fill-btn"
              @click="fillRemainder"
            >
              补齐剩余
            </button>
          </div>

          <div v-if="splitExpanded" class="expense-split-panel">
            <div class="split-mode-switch" role="group" aria-label="分摊方式">
              <button type="button" :class="{ active: splitMode === 'EQUAL' }" :aria-pressed="splitMode === 'EQUAL'" @click="switchSplitMode('EQUAL')">平均分摊</button>
              <button type="button" :class="{ active: splitMode === 'WEIGHT' }" :aria-pressed="splitMode === 'WEIGHT'" @click="switchSplitMode('WEIGHT')">按份数</button>
              <button type="button" :class="{ active: splitMode === 'PERCENT' }" :aria-pressed="splitMode === 'PERCENT'" @click="switchSplitMode('PERCENT')">按百分比</button>
              <button type="button" :class="{ active: splitMode === 'EXACT' }" :aria-pressed="splitMode === 'EXACT'" @click="switchSplitMode('EXACT')">指定金额</button>
            </div>

            <ul v-if="splitMode === 'EQUAL' && preview.shares.length" class="split-detail-list">
              <li v-for="share in preview.shares" :key="share.memberId">
                <span class="split-member-info">
                  <MemberAvatar :name="memberName(share.memberId)" size="xs" />
                  <span>{{ memberName(share.memberId) }}</span>
                </span>
                <AmountText :fen="share.amountFen" size="sm" />
              </li>
            </ul>

            <ul v-else-if="splitMode === 'WEIGHT'" class="split-exact-list">
              <li v-for="memberId in participants" :key="memberId">
                <span class="split-member-info">
                  <MemberAvatar :name="memberName(memberId)" size="xs" />
                  <span>{{ memberName(memberId) }}</span>
                </span>
                <div class="split-computed-row">
                  <AmountText
                    v-if="shareFenById.has(memberId)"
                    :fen="shareFenById.get(memberId)!"
                    size="sm"
                  />
                  <label class="exact-input-wrap">
                    <span class="sr-only">{{ memberName(memberId) }}份数</span>
                    <input
                      :value="weights[memberId] ?? ''"
                      type="text"
                      inputmode="decimal"
                      placeholder="1"
                      class="tabular-amount"
                      @input="onWeightInput(memberId, $event)"
                    >
                    <span aria-hidden="true">份</span>
                  </label>
                </div>
              </li>
            </ul>

            <ul v-else-if="splitMode === 'PERCENT'" class="split-exact-list">
              <li v-for="memberId in participants" :key="memberId">
                <span class="split-member-info">
                  <MemberAvatar :name="memberName(memberId)" size="xs" />
                  <span>{{ memberName(memberId) }}</span>
                </span>
                <div class="split-computed-row">
                  <AmountText
                    v-if="shareFenById.has(memberId)"
                    :fen="shareFenById.get(memberId)!"
                    size="sm"
                  />
                  <label class="exact-input-wrap">
                    <span class="sr-only">{{ memberName(memberId) }}百分比</span>
                    <input
                      :value="percents[memberId] ?? ''"
                      type="text"
                      inputmode="decimal"
                      placeholder="0"
                      class="tabular-amount"
                      @input="onPercentInput(memberId, $event)"
                    >
                    <span aria-hidden="true">%</span>
                  </label>
                </div>
              </li>
            </ul>

            <ul v-else-if="splitMode === 'EXACT'" class="split-exact-list">
              <li v-for="memberId in participants" :key="memberId">
                <span class="split-member-info">
                  <MemberAvatar :name="memberName(memberId)" size="xs" />
                  <span>{{ memberName(memberId) }}</span>
                </span>
                <label class="exact-input-wrap">
                  <span class="sr-only">{{ memberName(memberId) }}承担金额（元）</span>
                  <span aria-hidden="true">¥</span>
                  <input
                    :value="exact[memberId] ?? ''"
                    type="text"
                    inputmode="decimal"
                    placeholder="0.00"
                    class="tabular-amount"
                    @input="onExactInput(memberId, $event)"
                  >
                </label>
              </li>
            </ul>
          </div>
        </div>

        <div class="expense-meta-row">
          <label class="date-pill-wrap">
            <span class="date-pill-btn" aria-hidden="true">
              <AppIcon name="calendar" :size="15" />
              <span>{{ datePillLabel }}</span>
            </span>
            <input
              ref="dateInput"
              v-model="date"
              class="date-native-overlay"
              type="date"
              required
              aria-label="发生日期"
              @click="openDatePicker"
            >
          </label>
        </div>
      </fieldset>

      <div v-if="confirmDiscard" class="discard-bar" role="alert">
        <span>有未保存的记录，确定放弃吗？</span>
        <div class="discard-actions">
          <button type="button" class="secondary" @click="confirmDiscard = false">继续编辑</button>
          <button type="button" class="danger-button" @click="discardAndClose">放弃</button>
        </div>
      </div>

      <p v-if="error" class="error expense-modal-error" role="alert">{{ error }}</p>
    </form>

    <template #footer>
      <div class="expense-modal-footer">
        <span class="expense-recorder">由 {{ recorderName }} 记下</span>
        <div class="expense-footer-actions">
          <button
            type="button"
            class="secondary expense-save-more-btn"
            :disabled="!canSubmit"
            @click="submit(true)"
          >
            保存并再记一笔
          </button>
          <button
            type="button"
            class="primary expense-submit-btn"
            :disabled="!canSubmit"
            @click="submit(false)"
          >
            <span v-if="busy" class="mini-spinner" aria-hidden="true"></span>
            <span>{{ busy ? '保存中…' : '保存这笔' }}</span>
          </button>
        </div>
      </div>
    </template>
  </UiModal>
</template>

<style scoped>
.expense-modal-form { display: grid; gap: 16px; }
.expense-modal-fields { display: grid; gap: 18px; margin: 0; padding: 0; border: 0; min-width: 0; }
.expense-hero-block { display: grid; gap: 12px; padding-top: 4px; }
.expense-hero-block.is-flash .expense-amount-wrap { border-bottom-color: var(--danger); }
.expense-amount-wrap {
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 6px;
  padding: 6px 8px 10px;
  border-bottom: 1.5px solid var(--border-hairline);
  transition: border-color var(--transition-soft);
}
.expense-amount-wrap:focus-within { border-bottom-color: var(--brand-primary); }
.expense-currency { font-size: 24px; font-weight: 600; color: var(--text-muted); line-height: 1; }
.expense-hero-input {
  width: 100%;
  max-width: 240px;
  min-width: 0;
  min-height: 52px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--text-primary);
  font-family: var(--number-font);
  font-size: clamp(32px, 9vw, 40px);
  font-weight: 600;
  line-height: 1.15;
  text-align: center;
}
.expense-hero-input:focus-visible { outline: none; box-shadow: none; }
.expense-hero-input::placeholder { color: var(--text-muted); opacity: 0.65; }
.expense-note-input {
  width: 100%;
  min-height: 44px;
  padding: 10px 14px;
  border: 1px solid transparent;
  border-radius: var(--radius-control);
  background: var(--bg-subtle);
  color: var(--text-primary);
  font-size: 16px;
}
.expense-note-input:focus { background: var(--bg-surface); border-color: var(--brand-primary); }

.expense-category-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.category-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 0 13px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 500;
  transition: transform var(--transition-soft), background-color var(--transition-soft), color var(--transition-soft), border-color var(--transition-soft);
}
.category-pill:active { transform: scale(0.97); }
.category-pill.active[data-category='FOOD'] { background: var(--cat-food-bg); color: var(--cat-food-fg); border-color: color-mix(in srgb, var(--cat-food-fg) 28%, transparent); font-weight: 600; }
.category-pill.active[data-category='TRANSPORT'] { background: var(--cat-transport-bg); color: var(--cat-transport-fg); border-color: color-mix(in srgb, var(--cat-transport-fg) 28%, transparent); font-weight: 600; }
.category-pill.active[data-category='HOUSING'] { background: var(--cat-housing-bg); color: var(--cat-housing-fg); border-color: color-mix(in srgb, var(--cat-housing-fg) 28%, transparent); font-weight: 600; }
.category-pill.active[data-category='OTHER'] { background: var(--cat-other-bg); color: var(--cat-other-fg); border-color: color-mix(in srgb, var(--cat-other-fg) 28%, transparent); font-weight: 600; }

.expense-block { display: grid; gap: 10px; min-width: 0; }
.expense-block-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.expense-block-label { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; font-weight: 600; color: var(--text-primary); }
.mode-tag { padding: 2px 8px; border-radius: var(--radius-pill); background: var(--bg-subtle); color: var(--text-secondary); font-size: 11px; font-weight: 500; }
.expense-block-tools { display: inline-flex; align-items: center; gap: 8px; }
.mini-link, .split-toggle-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 36px;
  padding: 0 8px;
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--brand-primary);
  font-size: 12px;
  font-weight: 500;
}
.mini-link:hover, .split-toggle-btn:hover { background: var(--bg-accent-soft); }
.split-toggle-btn .is-rotated { transform: rotate(180deg); }

.member-chip-list { display: flex; flex-wrap: wrap; gap: 8px; }
.member-chip-list.is-scrollable { max-height: 96px; overflow-y: auto; padding-right: 4px; }
.member-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 4px 12px 4px 6px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 500;
  max-width: 100%;
}
.member-chip span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 140px; }
.member-chip.active {
  background: var(--bg-accent-soft);
  border-color: color-mix(in srgb, var(--brand-primary) 42%, transparent);
  color: var(--brand-primary);
  font-weight: 600;
}

.expense-inline-hint { margin: 0; font-size: 12px; color: var(--status-payable-fg); }
.expense-preview-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 14px;
  border-radius: var(--radius-control);
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 14px;
  line-height: 1.5;
}
.expense-preview-strip.is-error { background: var(--status-payable-bg); color: var(--status-payable-fg); }
.mini-fill-btn {
  flex: none;
  min-height: 32px;
  padding: 0 10px;
  border: 1px solid color-mix(in srgb, var(--status-payable-fg) 35%, transparent);
  border-radius: var(--radius-pill);
  background: var(--bg-surface);
  color: var(--status-payable-fg);
  font-size: 12px;
  font-weight: 600;
}

.expense-split-panel {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-surface);
}
.split-mode-switch {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 4px;
  padding: 3px;
  border-radius: 14px;
  background: var(--bg-subtle);
}
.split-mode-switch > button {
  min-height: 44px;
  padding: 0 8px;
  border: 0;
  border-radius: 11px;
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  font-weight: 500;
}
.split-computed-row { display: inline-flex; align-items: center; gap: 8px; flex: none; }
@media (max-width: 480px) {
  .split-mode-switch { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.split-mode-switch > button.active {
  background: var(--bg-surface);
  color: var(--text-primary);
  font-weight: 600;
  box-shadow: 0 1px 4px rgba(45, 38, 28, 0.08);
}

.split-detail-list, .split-exact-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.split-detail-list > li, .split-exact-list > li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 36px;
}
.split-member-info { display: inline-flex; align-items: center; gap: 8px; min-width: 0; font-size: 13px; color: var(--text-primary); }
.split-member-info > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.exact-input-wrap {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  width: 112px;
  padding: 0 10px;
  border: 1px solid var(--field-border);
  border-radius: 10px;
  background: var(--bg-subtle);
}
.exact-input-wrap input {
  width: 100%;
  min-height: 36px;
  padding: 0;
  border: 0;
  background: transparent;
  text-align: right;
  font-size: 14px;
}
.exact-input-wrap input:focus-visible { outline: none; box-shadow: none; }
.exact-input-wrap:focus-within { border-color: var(--brand-primary); background: var(--bg-surface); box-shadow: var(--focus-ring); }

.expense-meta-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.date-pill-wrap { position: relative; display: inline-flex; }
.date-pill-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 0 14px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-subtle);
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 500;
  pointer-events: none;
}
.date-native-overlay {
  position: absolute;
  inset: 0;
  z-index: 1;
  width: 100%;
  height: 100%;
  min-height: 44px;
  font-size: 16px;
  opacity: 0;
  cursor: pointer;
  -webkit-appearance: none;
  appearance: none;
}
.date-pill-wrap:focus-within .date-pill-btn {
  border-color: var(--brand-primary);
  box-shadow: var(--focus-ring);
  color: var(--brand-primary);
}

.discard-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 12px;
  border: 1px solid var(--danger-border);
  border-radius: var(--radius-control);
  background: var(--danger-bg);
  color: var(--danger);
  font-size: 13px;
}
.discard-actions { display: inline-flex; gap: 8px; }
.discard-actions > button { min-height: 44px; padding: 0 12px; font-size: 14px; }

.expense-modal-error { margin: 0; }
.expense-modal-footer { display: flex; align-items: center; justify-content: space-between; gap: 10px 12px; flex-wrap: wrap; }
.expense-recorder { min-width: 0; font-size: 13px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.expense-footer-actions { display: inline-flex; align-items: center; gap: 8px; margin-left: auto; flex-wrap: wrap; max-width: 100%; }
.expense-save-more-btn { min-height: 46px; padding: 0 12px; font-size: 14px; white-space: nowrap; }
.expense-submit-btn { display: inline-flex; align-items: center; gap: 8px; min-width: 106px; min-height: 46px; flex-shrink: 0; justify-content: center; white-space: nowrap; }
.mini-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: var(--on-brand);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 700px) {
  .exact-input-wrap input { font-size: 16px; }
  .expense-footer-actions { width: 100%; margin-left: 0; display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .expense-save-more-btn, .expense-submit-btn { width: 100%; min-width: 0; padding: 0 10px; }
}
@media (prefers-reduced-motion: reduce) {
  .category-pill:active { transform: none; }
  .mini-spinner { animation: none; }
}
</style>
