import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DATE_PRESETS,
  formatLocalIsoDate,
  resolveDatePresetRange,
  hasActiveLocalFilter,
  filterLoadedExpenses,
  type ExpenseLocalFilter,
} from '../../apps/web/src/finance.ts';
import type { ExpenseDto } from '../../packages/contracts/src/index.ts';

function expense(overrides: Partial<ExpenseDto> = {}): ExpenseDto {
  return {
    id: 'e', bookId: 'b', createdByMemberId: 'm1', revision: '1', etag: 'etag-1',
    isVoided: false, changedByMemberId: 'm1', createdAt: '2026-11-18T00:00:00Z',
    paidByMemberId: 'm1', amountFen: '1200', splitMode: 'EQUAL',
    shares: [{ memberId: 'm1', amountFen: '600' }, { memberId: 'm2', amountFen: '600' }],
    category: 'FOOD', occurredOn: '2026-11-18', note: '周末晚餐',
    ...overrides,
  };
}

const names: Record<string, string> = { m1: '林清', m2: '许宁', m3: '阿哲' };
const ctx = { ownMemberId: 'm1', memberName: (id: string) => names[id] ?? '历史成员' };
const clean: ExpenseLocalFilter = { keyword: '', paidByMemberId: '', onlyMine: false, hideVoided: false };

test('resolveDatePresetRange: 闰日、跨月、跨年与近30天均按本地自然日', () => {
  const leap = new Date(2024, 1, 29, 12, 30);
  assert.deepEqual(resolveDatePresetRange('this-month', leap), { from: '2024-02-01', to: '2024-02-29' });
  assert.deepEqual(resolveDatePresetRange('last-month', leap), { from: '2024-01-01', to: '2024-01-31' });
  assert.deepEqual(resolveDatePresetRange('last-30-days', leap), { from: '2024-01-31', to: '2024-02-29' });
  assert.deepEqual(resolveDatePresetRange('all', leap), { from: '', to: '' });

  const jan = new Date(2025, 0, 5, 9, 0);
  assert.deepEqual(resolveDatePresetRange('this-month', jan), { from: '2025-01-01', to: '2025-01-31' });
  assert.deepEqual(resolveDatePresetRange('last-month', jan), { from: '2024-12-01', to: '2024-12-31' });
  assert.deepEqual(resolveDatePresetRange('last-30-days', jan), { from: '2024-12-07', to: '2025-01-05' });

  assert.equal(DATE_PRESETS.length, 4);
  assert.deepEqual(DATE_PRESETS.map(item => item.id), ['this-month', 'last-month', 'last-30-days', 'all']);
  assert.equal(formatLocalIsoDate(new Date(2026, 0, 3)), '2026-01-03');
  assert.equal(formatLocalIsoDate(new Date(2026, 11, 25)), '2026-12-25');
});

test('hasActiveLocalFilter: 空白关键词不算激活，任一条件激活即为 true', () => {
  assert.equal(hasActiveLocalFilter(clean), false);
  assert.equal(hasActiveLocalFilter({ ...clean, keyword: '   ' }), false);
  for (const filter of [
    { ...clean, keyword: ' 晚餐 ' },
    { ...clean, paidByMemberId: 'm2' },
    { ...clean, onlyMine: true },
    { ...clean, hideVoided: true },
  ]) assert.equal(hasActiveLocalFilter(filter), true);
});

test('filterLoadedExpenses: 空条件原样返回、hideVoided 与按垫付人筛选', () => {
  const rows = [
    expense({ id: 'a', note: '周末晚餐', category: 'FOOD' }),
    expense({ id: 'b', note: '打车去机场', category: 'TRANSPORT', paidByMemberId: 'm2' }),
    expense({ id: 'c', note: '房租水电', category: 'HOUSING', isVoided: true }),
  ];
  assert.deepEqual(filterLoadedExpenses(rows, clean, ctx).map(row => row.id), ['a', 'b', 'c']);
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, hideVoided: true }, ctx).map(row => row.id), ['a', 'b']);
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, paidByMemberId: 'm2' }, ctx).map(row => row.id), ['b']);
  assert.deepEqual(filterLoadedExpenses([], clean, ctx), []);
});

test('filterLoadedExpenses: 只看与我相关使用纯 BigInt 份额，付款人可不在分摊内', () => {
  const rows = [
    expense({ id: 'mine-payer', paidByMemberId: 'm1', shares: [{ memberId: 'm2', amountFen: '1200' }] }),
    expense({ id: 'mine-share', paidByMemberId: 'm2', amountFen: '300000000000000001',
      shares: [{ memberId: 'm1', amountFen: '300000000000000001' }] }),
    expense({ id: 'zero-share', paidByMemberId: 'm3', shares: [
      { memberId: 'm1', amountFen: '0' }, { memberId: 'm3', amountFen: '500' },
    ] }),
    expense({ id: 'unrelated', paidByMemberId: 'm3', shares: [{ memberId: 'm2', amountFen: '700' }] }),
  ];
  assert.deepEqual(
    filterLoadedExpenses(rows, { ...clean, onlyMine: true }, ctx).map(row => row.id),
    ['mine-payer', 'mine-share'],
  );
});

test('filterLoadedExpenses: 关键词匹配用途、分类中文名与垫付人，忽略大小写与首尾空格', () => {
  const rows = [
    expense({ id: 'a', note: 'Weekend DINNER', category: 'FOOD', paidByMemberId: 'm1' }),
    expense({ id: 'b', note: '打车去机场', category: 'TRANSPORT', paidByMemberId: 'm2' }),
    expense({ id: 'c', note: '房租', category: 'HOUSING', paidByMemberId: 'm3' }),
  ];
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, keyword: '  dinner ' }, ctx).map(row => row.id), ['a']);
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, keyword: '交通' }, ctx).map(row => row.id), ['b']);
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, keyword: '许宁' }, ctx).map(row => row.id), ['b']);
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, keyword: '历史成员' }, ctx).map(row => row.id), []);
  assert.deepEqual(filterLoadedExpenses(rows, { ...clean, keyword: '不存在的用途' }, ctx), []);
});

test('filterLoadedExpenses: 多条件按 AND 组合，且零命中返回空数组', () => {
  const rows = [
    expense({ id: 'a', note: '周末晚餐', category: 'FOOD', paidByMemberId: 'm1' }),
    expense({ id: 'b', note: '周末打车', category: 'TRANSPORT', paidByMemberId: 'm2', isVoided: true }),
    expense({ id: 'c', note: '周末买菜', category: 'FOOD', paidByMemberId: 'm2',
      shares: [{ memberId: 'm2', amountFen: '500' }] }),
  ];
  const filter: ExpenseLocalFilter = {
    keyword: '周末', paidByMemberId: 'm2', onlyMine: false, hideVoided: true,
  };
  assert.deepEqual(filterLoadedExpenses(rows, filter, ctx).map(row => row.id), ['c']);
  assert.deepEqual(filterLoadedExpenses(rows, { ...filter, onlyMine: true }, ctx), []);
});
