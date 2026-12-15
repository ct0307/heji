<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { BookDto, ExpenseCategory, ExpenseDto, FinanceSnapshotDto, MemberDto, ShareDto, SplitMode } from '../../../../packages/contracts/src/index.ts';
import { parsePercentBp, parseWeightScaled, parseYuan, splitByPercentages, splitByWeights, splitEqual, splitEqualPercentages } from '../../../../packages/domain/src/ledger.ts';
import { api, ClientFault } from '../api.ts';
import { categoryNames, createIntent, money, shareYuan } from '../finance.ts';
import { showToast } from '../toast.ts';
import AmountText from './ui/AmountText.vue';
import AppIcon, { type AppIconName } from './ui/AppIcon.vue';
import CategoryBadge from './ui/CategoryBadge.vue';
import MemberAvatar from './ui/MemberAvatar.vue';
import UiDrawer from './ui/UiDrawer.vue';

const props = defineProps<{
  open: boolean;
  expenseId: string | null;
  book: BookDto;
  members: MemberDto[];
  snapshot: FinanceSnapshotDto;
}>();

const emit = defineEmits<{
  close: [];
  changed: [];
}>();

const CATEGORY_OPTIONS: readonly { code: ExpenseCategory; label: string; icon: AppIconName }[] = [
  { code: 'FOOD', label: '餐饮', icon: 'utensils' },
  { code: 'TRANSPORT', label: '交通', icon: 'car' },
  { code: 'HOUSING', label: '住宿 / 合租', icon: 'home' },
  { code: 'OTHER', label: '其他', icon: 'sparkles' },
];

const loading = ref(false);
const busy = ref(false);
const error = ref('');
const notice = ref('');
const conflicted = ref(false);
const editing = ref<ExpenseDto | null>(null);
const history = ref<ExpenseDto[]>([]);

type InputSplitMode = 'EQUAL' | 'WEIGHT' | 'PERCENT' | 'EXACT';

const amount = ref('');
const paidBy = ref('');
const splitMode = ref<InputSplitMode>('EQUAL');
const participants = ref<string[]>([]);
const exact = ref<Record<string, string>>({});
const weights = ref<Record<string, string>>({});
const percents = ref<Record<string, string>>({});
const category = ref<ExpenseCategory>('FOOD');
const date = ref('');
const note = ref('');
const voidReason = ref('');
const dateInput = ref<HTMLInputElement | null>(null);

const intent = createIntent();
let drawerSession = 0;

function isSessionCurrent(session: number, bookId: string, expenseId: string | null) {
  return session === drawerSession && props.open && props.book.id === bookId && props.expenseId === expenseId;
}

const basePath = computed(() => `/books/${props.book.id}/expenses`);
const memberName = (id: string) => props.members.find(member => member.id === id)?.displayName ?? '历史成员';
const selectablePayers = computed(() => props.members.filter(member => member.status === 'ACTIVE' || member.id === paidBy.value));
const selectableParticipants = computed(() => props.members.filter(member => member.status === 'ACTIVE' || participants.value.includes(member.id)));
const isRecorder = computed(() => !!editing.value && editing.value.createdByMemberId === props.snapshot.memberId);
const frozen = computed(() => !!editing.value && [editing.value.paidByMemberId, ...editing.value.shares.map(s => s.memberId)]
  .some(id => props.members.find(m => m.id === id)?.status !== 'ACTIVE'));
const editable = computed(() => isRecorder.value && !props.book.isArchived && !editing.value?.isVoided);

function applyExpenseToDraft(item: ExpenseDto) {
  amount.value = money(item.amountFen);
  paidBy.value = item.paidByMemberId;
  splitMode.value = item.splitMode;
  participants.value = item.shares.map(share => share.memberId);
  exact.value = Object.fromEntries(item.shares.map(share => [share.memberId, money(share.amountFen)]));
  weights.value = {};
  percents.value = {};
  category.value = item.category;
  date.value = item.occurredOn;
  note.value = item.note;
  voidReason.value = '';
}

async function loadDetail(id: string) {
  const session = ++drawerSession;
  const targetBookId = props.book.id;
  loading.value = true;
  busy.value = false;
  error.value = '';
  notice.value = '';
  conflicted.value = false;
  editing.value = null;
  history.value = [];
  intent.reset();
  try {
    const [detail, revisions] = await Promise.all([
      api<ExpenseDto>(`/books/${targetBookId}/expenses/${id}`),
      api<ExpenseDto[]>(`/books/${targetBookId}/expenses/${id}/history`),
    ]);
    if (!isSessionCurrent(session, targetBookId, id)) return;
    editing.value = detail;
    history.value = revisions;
    applyExpenseToDraft(detail);
  } catch (cause) {
    if (isSessionCurrent(session, targetBookId, id)) {
      error.value = cause instanceof Error ? cause.message : '无法打开支出详情';
    }
  } finally {
    if (isSessionCurrent(session, targetBookId, id)) loading.value = false;
  }
}

watch([() => props.open, () => props.book.id, () => props.expenseId], ([isOpen, , id]) => {
  if (!isOpen || !id) {
    drawerSession++;
    loading.value = false;
    busy.value = false;
    return;
  }
  void loadDetail(id);
}, { immediate: true });

onBeforeUnmount(() => {
  drawerSession++;
});

function formatBpText(bp: bigint): string {
  return `${bp / 100n}.${String(bp % 100n).padStart(2, '0')}`;
}

const preview = computed<{ shares: ShareDto[]; difference: bigint; percentDifferenceBp: bigint; issue: string }>(() => {
  try {
    const total = parseYuan(amount.value);
    if (!participants.value.length) {
      return { shares: [], difference: total, percentDifferenceBp: 0n, issue: '请至少选择一位分摊成员' };
    }
    if (splitMode.value === 'EQUAL') {
      const shares = splitEqual(total, participants.value).map(item => ({
        memberId: item.memberId, amountFen: item.amountFen.toString(),
      }));
      return { shares, difference: 0n, percentDifferenceBp: 0n, issue: '' };
    }
    if (splitMode.value === 'WEIGHT') {
      const entries = participants.value.map(memberId => ({ memberId, weight: weights.value[memberId]?.trim() || '0' }));
      const shares = splitByWeights(total, entries).map(item => ({
        memberId: item.memberId, amountFen: item.amountFen.toString(),
      }));
      return { shares, difference: 0n, percentDifferenceBp: 0n, issue: '' };
    }
    if (splitMode.value === 'PERCENT') {
      const entries = participants.value.map(memberId => ({ memberId, percent: percents.value[memberId]?.trim() || '0' }));
      const sumBp = entries.reduce((sum, item) => sum + parsePercentBp(item.percent), 0n);
      const percentDifferenceBp = 10000n - sumBp;
      if (percentDifferenceBp !== 0n) return { shares: [], difference: 0n, percentDifferenceBp, issue: '' };
      const shares = splitByPercentages(total, entries).map(item => ({
        memberId: item.memberId, amountFen: item.amountFen.toString(),
      }));
      return { shares, difference: 0n, percentDifferenceBp: 0n, issue: '' };
    }
    const shares = participants.value.map(memberId => ({
      memberId, amountFen: shareYuan(exact.value[memberId]?.trim() || '0'),
    }));
    const assigned = shares.reduce((sum, item) => sum + BigInt(item.amountFen), 0n);
    return { shares, difference: total - assigned, percentDifferenceBp: 0n, issue: '' };
  } catch (cause) {
    return {
      shares: [], difference: 0n, percentDifferenceBp: 0n,
      issue: amount.value ? (cause instanceof Error ? cause.message : '金额无效') : '请输入有效金额',
    };
  }
});

const shareFenById = computed(() => {
  const map = new Map<string, string>();
  for (const share of preview.value.shares) map.set(share.memberId, share.amountFen);
  return map;
});

const canFillRemainder = computed(() => editable.value && !frozen.value && !busy.value
  && ((splitMode.value === 'EXACT' && preview.value.difference > 0n)
    || (splitMode.value === 'PERCENT' && preview.value.percentDifferenceBp > 0n)));

function toggleParticipant(memberId: string, event: Event) {
  const input = event.target as HTMLInputElement;
  if (!editable.value || frozen.value || busy.value) {
    input.checked = participants.value.includes(memberId);
    return;
  }
  if (participants.value.includes(memberId)) {
    if (participants.value.length <= 1) {
      input.checked = true;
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
    if (nextBp <= 10000n) percents.value = { ...percents.value, [targetId]: formatBpText(nextBp) };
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

async function refreshVersion() {
  if (!editing.value || busy.value) return;
  const session = drawerSession;
  const targetBookId = props.book.id;
  const targetExpenseId = editing.value.id;
  busy.value = true;
  error.value = '';
  try {
    const [latest, revisions] = await Promise.all([
      api<ExpenseDto>(`/books/${targetBookId}/expenses/${targetExpenseId}`),
      api<ExpenseDto[]>(`/books/${targetBookId}/expenses/${targetExpenseId}/history`),
    ]);
    if (!isSessionCurrent(session, targetBookId, targetExpenseId)) return;
    editing.value = latest;
    history.value = revisions;
    conflicted.value = false;
    notice.value = '已读取最新记录，当前输入已保留。请对照最新金额后再保存。';
    intent.reset();
  } catch (cause) {
    if (isSessionCurrent(session, targetBookId, targetExpenseId)) {
      error.value = cause instanceof Error ? cause.message : '无法读取最新版本';
    }
  } finally {
    if (isSessionCurrent(session, targetBookId, targetExpenseId)) busy.value = false;
  }
}

async function save() {
  if (!editing.value || busy.value || !editable.value) return;
  const session = drawerSession;
  const targetBookId = props.book.id;
  const targetExpenseId = editing.value.id;
  const targetEtag = editing.value.etag;
  busy.value = true;
  error.value = '';
  try {
    let body: Record<string, unknown>;
    if (frozen.value) {
      // 冻结记录仅允许录入者补备注：不得以任何分摊预览校验拦截保存。
      body = { note: note.value };
    } else {
      if (preview.value.issue) throw new Error(preview.value.issue);
      if (preview.value.difference !== 0n || preview.value.percentDifferenceBp !== 0n) {
        throw new Error('指定分摊合计须等于支出金额');
      }
      const payloadSplitMode: SplitMode = splitMode.value === 'EQUAL' ? 'EQUAL' : 'EXACT';
      body = {
        paidByMemberId: paidBy.value,
        amountFen: parseYuan(amount.value).toString(),
        splitMode: payloadSplitMode,
        ...(payloadSplitMode === 'EQUAL'
          ? { participantMemberIds: [...participants.value].sort() }
          : { shares: preview.value.shares }),
        category: category.value,
        occurredOn: date.value,
        note: note.value,
      };
    }
    const target = `/books/${targetBookId}/expenses/${targetExpenseId}`;
    await api<ExpenseDto>(target, 'PATCH', body, intent.headers(target, body, targetEtag));
    if (!isSessionCurrent(session, targetBookId, targetExpenseId)) return;
    intent.reset();
    showToast('支出修改已保存');
    emit('changed');
    emit('close');
  } catch (cause) {
    if (isSessionCurrent(session, targetBookId, targetExpenseId)) {
      error.value = cause instanceof Error ? cause.message : '保存失败，输入已保留';
      conflicted.value = cause instanceof ClientFault && cause.status === 412;
    }
  } finally {
    if (isSessionCurrent(session, targetBookId, targetExpenseId)) busy.value = false;
  }
}

async function voidExpense() {
  if (!editing.value || busy.value || !editable.value || frozen.value) return;
  const session = drawerSession;
  const targetBookId = props.book.id;
  const targetExpenseId = editing.value.id;
  const targetEtag = editing.value.etag;
  busy.value = true;
  error.value = '';
  try {
    if (!voidReason.value.trim()) throw new Error('请填写作废原因');
    const target = `/books/${targetBookId}/expenses/${targetExpenseId}/void`;
    const body = { note: voidReason.value };
    await api(target, 'POST', body, intent.headers(target, body, targetEtag));
    if (!isSessionCurrent(session, targetBookId, targetExpenseId)) return;
    intent.reset();
    showToast('支出已作废，历史已保留');
    emit('changed');
    emit('close');
  } catch (cause) {
    if (isSessionCurrent(session, targetBookId, targetExpenseId)) {
      error.value = cause instanceof Error ? cause.message : '无法作废';
      conflicted.value = cause instanceof ClientFault && cause.status === 412;
    }
  } finally {
    if (isSessionCurrent(session, targetBookId, targetExpenseId)) busy.value = false;
  }
}
</script>

<template>
  <UiDrawer
    :open="open"
    title="开销详情"
    width="420px"
    :locked="busy"
    close-label="关闭开销详情"
    @request-close="!busy && emit('close')"
  >
    <p v-if="loading" class="muted" role="status">正在读取开销详情…</p>
    <p v-else-if="error && !editing" class="error" role="alert">
      {{ error }}
      <button v-if="expenseId" type="button" class="text-button" @click="loadDetail(expenseId)">重试</button>
    </p>

    <div v-else-if="editing" class="drawer-body">
      <div class="drawer-summary-card">
        <CategoryBadge :category="editing.category" size="md" />
        <div class="drawer-summary-copy">
          <strong>{{ editing.note || categoryNames[editing.category] }}</strong>
          <span class="muted small">{{ editing.occurredOn }} · {{ memberName(editing.paidByMemberId) }}垫付</span>
        </div>
        <AmountText :fen="editing.amountFen" size="lg" :class="{ voided: editing.isVoided }" />
      </div>

      <p v-if="frozen" class="notice">涉及已退出成员，财务信息已冻结；有效录入者仍可补充备注。</p>
      <p v-if="editing.isVoided" class="notice">这笔开销已作废，仅保留历史。</p>
      <p v-if="!isRecorder" class="notice">由 {{ memberName(editing.createdByMemberId) }} 记下，只有录入人可以修改。</p>
      <p v-if="book.isArchived" class="notice">当前账本已归档，仅可查看历史记录。</p>

      <p v-if="conflicted" class="error" role="alert">
        记录已被更新，当前输入已保留。<template v-if="error && !error.includes('记录已被更新')">（{{ error }}）</template>
        <button type="button" class="text-button" :disabled="busy" @click="refreshVersion">保留输入，读取最新版本</button>
      </p>
      <p v-else-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="notice" class="success-note" role="status">{{ notice }}</p>

      <p class="muted small drawer-latest-line">最新记录：¥{{ money(editing.amountFen) }} · {{ editing.occurredOn }} · {{ memberName(editing.paidByMemberId) }}垫付</p>

      <form class="drawer-form" @submit.prevent="save">
        <fieldset :disabled="!editable || frozen || busy" class="drawer-fieldset">
          <legend class="sr-only">开销财务字段</legend>

          <label>
            金额（元）
            <input v-model="amount" class="tabular-amount" inputmode="decimal" placeholder="0.00" required aria-label="开销金额（元）">
          </label>

          <div class="drawer-field-group" role="group" aria-label="消费分类">
            <span class="field-label">分类</span>
            <div class="drawer-pills">
              <button
                v-for="item in CATEGORY_OPTIONS"
                :key="item.code"
                type="button"
                class="drawer-pill"
                :class="{ active: category === item.code }"
                :aria-pressed="category === item.code"
                @click="category = item.code"
              >
                <AppIcon :name="item.icon" :size="14" />
                <span>{{ item.label }}</span>
              </button>
            </div>
          </div>

          <div class="drawer-field-group" role="group" aria-label="实际付款人">
            <span class="field-label">实际付款人</span>
            <div class="drawer-pills">
              <button
                v-for="member in selectablePayers"
                :key="member.id"
                type="button"
                class="drawer-pill"
                :class="{ active: paidBy === member.id }"
                :disabled="member.status !== 'ACTIVE'"
                :aria-pressed="paidBy === member.id"
                @click="paidBy = member.id"
              >
                <MemberAvatar :name="member.displayName" size="xs" />
                <span>{{ member.displayName }}{{ member.status === 'LEFT' ? '（已退出）' : '' }}</span>
              </button>
            </div>
          </div>

          <div class="drawer-field-group">
            <span class="field-label">发生日期</span>
            <label class="drawer-date-wrap">
              <span class="drawer-date-pill" aria-hidden="true">
                <AppIcon name="calendar" :size="15" />
                <span>{{ date || '选择日期' }}</span>
              </span>
              <input ref="dateInput" v-model="date" class="drawer-date-native" type="date" required aria-label="发生日期" @click="openDatePicker">
            </label>
          </div>

          <div class="drawer-field-group">
            <span class="field-label">分摊方式</span>
            <div class="drawer-mode-switch">
              <button type="button" :class="{ active: splitMode === 'EQUAL' }" :aria-pressed="splitMode === 'EQUAL'" @click="switchSplitMode('EQUAL')">均分</button>
              <button type="button" :class="{ active: splitMode === 'WEIGHT' }" :aria-pressed="splitMode === 'WEIGHT'" @click="switchSplitMode('WEIGHT')">按份数</button>
              <button type="button" :class="{ active: splitMode === 'PERCENT' }" :aria-pressed="splitMode === 'PERCENT'" @click="switchSplitMode('PERCENT')">按百分比</button>
              <button type="button" :class="{ active: splitMode === 'EXACT' }" :aria-pressed="splitMode === 'EXACT'" @click="switchSplitMode('EXACT')">指定金额</button>
            </div>
          </div>

          <div class="drawer-field-group">
            <span class="field-label">参与分摊的成员</span>
            <ul class="drawer-share-list">
              <li v-for="member in selectableParticipants" :key="member.id">
                <label class="drawer-check-row">
                  <input type="checkbox" :checked="participants.includes(member.id)" @change="toggleParticipant(member.id, $event)">
                  <MemberAvatar :name="member.displayName" size="xs" />
                  <span>{{ member.displayName }}{{ member.status === 'LEFT' ? '（已退出）' : '' }}</span>
                </label>
                <input
                  v-if="splitMode === 'EXACT' && participants.includes(member.id)"
                  v-model="exact[member.id]"
                  class="drawer-exact-input tabular-amount"
                  inputmode="decimal"
                  placeholder="0.00"
                  :aria-label="member.displayName + '承担金额（元）'"
                >
                <div v-else-if="splitMode === 'WEIGHT' && participants.includes(member.id)" class="drawer-share-field">
                  <input
                    v-model="weights[member.id]"
                    class="drawer-exact-input drawer-share-input tabular-amount"
                    inputmode="decimal"
                    placeholder="1"
                    :aria-label="member.displayName + '份数'"
                  >
                  <AmountText v-if="shareFenById.has(member.id)" :fen="shareFenById.get(member.id)!" size="sm" />
                </div>
                <div v-else-if="splitMode === 'PERCENT' && participants.includes(member.id)" class="drawer-share-field">
                  <input
                    v-model="percents[member.id]"
                    class="drawer-exact-input drawer-share-input tabular-amount"
                    inputmode="decimal"
                    placeholder="0"
                    :aria-label="member.displayName + '百分比'"
                  >
                  <span class="drawer-share-suffix" aria-hidden="true">%</span>
                  <AmountText v-if="shareFenById.has(member.id)" :fen="shareFenById.get(member.id)!" size="sm" />
                </div>
                <AmountText
                  v-else-if="participants.includes(member.id) && shareFenById.has(member.id)"
                  :fen="shareFenById.get(member.id)!"
                  size="sm"
                />
              </li>
            </ul>
            <p v-if="preview.issue" class="muted small">{{ preview.issue }}</p>
            <div v-else-if="splitMode === 'PERCENT' && preview.percentDifferenceBp !== 0n" class="drawer-remainder">
              <p class="error">
                百分比{{ preview.percentDifferenceBp > 0n ? '还差' : '超出' }} {{ formatBpText(preview.percentDifferenceBp < 0n ? -preview.percentDifferenceBp : preview.percentDifferenceBp) }}%
              </p>
              <button v-if="canFillRemainder" type="button" class="text-button" @click="fillRemainder">补齐剩余</button>
            </div>
            <div v-else-if="splitMode === 'EXACT' && preview.difference !== 0n" class="drawer-remainder">
              <p class="error">
                {{ preview.difference > 0n ? '还差' : '超出' }} ¥{{ money((preview.difference < 0n ? -preview.difference : preview.difference).toString()) }}
              </p>
              <button v-if="canFillRemainder" type="button" class="text-button" @click="fillRemainder">补齐剩余</button>
            </div>
          </div>
        </fieldset>

        <label>
          用途与备注
          <input v-model="note" maxlength="1000" :disabled="!editable || busy" placeholder="记下用途，便于大家核对">
        </label>

        <div v-if="editable" class="drawer-actions">
          <button class="primary" :disabled="busy || conflicted || (!frozen && (Boolean(preview.issue) || preview.difference !== 0n || preview.percentDifferenceBp !== 0n))">{{ busy ? '保存中…' : '保存修改' }}</button>
          <span class="muted small">由 {{ memberName(editing.createdByMemberId) }} 记下</span>
        </div>
      </form>

      <details class="drawer-disclosure">
        <summary>查看 {{ history.length }} 个历史版本</summary>
        <ol class="drawer-history-list">
          <li v-for="item in history" :key="item.revision">
            <strong>{{ item.isVoided ? '已作废' : '¥' + money(item.amountFen) }}</strong>
            <span> · {{ item.occurredOn }} · {{ memberName(item.changedByMemberId) }}修改</span>
            <p class="muted small">{{ item.note || '无备注' }}</p>
          </li>
        </ol>
      </details>

      <details v-if="editable && !frozen" class="drawer-disclosure drawer-danger-disclosure">
        <summary>作废这笔开销</summary>
        <p class="muted small">作废后不计入消费与分摊，历史及已有转账继续保留。</p>
        <label>
          作废原因
          <input v-model="voidReason" maxlength="1000" :disabled="busy">
        </label>
        <button type="button" class="danger-button" :disabled="busy || conflicted" @click="voidExpense">确认作废</button>
      </details>
    </div>
  </UiDrawer>
</template>

<style scoped>
.drawer-body { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; min-width: 0; }
.drawer-summary-card {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  padding: 14px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-subtle);
}
.drawer-summary-copy { display: grid; gap: 3px; flex: 1 1 120px; min-width: 0; }
.drawer-summary-copy strong { font-size: 17px; line-height: 1.5; overflow-wrap: anywhere; }
.drawer-summary-card > .amount { margin-left: auto; }
.drawer-latest-line { margin: 0; overflow-wrap: anywhere; }
.drawer-form, .drawer-fieldset { display: grid; gap: 16px; margin: 0; padding: 0; border: 0; min-width: 0; }
.drawer-field-group { display: grid; gap: 8px; }
.field-label { font-size: 13px; color: var(--text-secondary); }
.drawer-pills { display: flex; flex-wrap: wrap; gap: 8px; }
.drawer-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  max-width: 100%;
  padding: 4px 12px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 14px;
  overflow-wrap: anywhere;
}
.drawer-pill.active {
  background: var(--bg-accent-soft);
  border-color: color-mix(in srgb, var(--brand-primary) 42%, transparent);
  color: var(--brand-primary);
  font-weight: 600;
}
.drawer-date-wrap { position: relative; display: inline-flex; width: fit-content; }
.drawer-date-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 44px;
  padding: 0 14px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-pill);
  background: var(--bg-subtle);
  color: var(--text-primary);
  font-size: 14px;
  pointer-events: none;
}
.drawer-date-native {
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
.drawer-date-wrap:focus-within .drawer-date-pill {
  border-color: var(--brand-primary);
  box-shadow: var(--focus-ring);
  color: var(--brand-primary);
}
.drawer-mode-switch {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 4px;
  padding: 3px;
  border-radius: var(--radius-pill);
  background: var(--bg-subtle);
}
.drawer-mode-switch > button {
  min-width: 0;
  min-height: 44px;
  padding: 0 2px;
  border: 0;
  border-radius: var(--radius-pill);
  background: transparent;
  color: var(--text-secondary);
  font-size: 13px;
  overflow-wrap: anywhere;
}
.drawer-mode-switch > button.active {
  background: var(--bg-surface);
  color: var(--text-primary);
  font-weight: 600;
  box-shadow: 0 1px 4px rgba(45, 38, 28, 0.08);
}
.drawer-share-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.drawer-share-list > li { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.drawer-check-row { display: inline-flex; align-items: center; gap: 8px; min-width: 0; min-height: 44px; font-size: 13px; overflow-wrap: anywhere; }
.drawer-check-row input { width: 16px; height: 16px; min-height: 16px; accent-color: var(--brand-primary); }
.drawer-exact-input { width: 96px; min-height: 44px; padding: 6px 10px; font-size: 14px; text-align: right; }
.drawer-actions { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px; }
.drawer-actions .primary { min-height: 46px; }
.drawer-disclosure {
  padding: 6px 14px;
  border: 1px solid var(--border-hairline);
  border-radius: var(--radius-control);
  background: var(--bg-subtle);
  display: grid;
  gap: 10px;
}
.drawer-disclosure > summary { cursor: pointer; min-height: 44px; padding-block: 10px; font-size: 15px; font-weight: 600; color: var(--text-primary); }
.drawer-history-list { margin: 8px 0 0; padding-left: 18px; display: grid; gap: 8px; font-size: 13px; overflow-wrap: anywhere; }
.drawer-danger-disclosure { background: var(--danger-bg); border-color: var(--danger-border); }
@media (max-width: 700px) {
  .drawer-mode-switch { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .drawer-exact-input { font-size: 16px; }
}
.voided { text-decoration: line-through; opacity: 0.6; }
</style>
