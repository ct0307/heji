import test from 'node:test';
import assert from 'node:assert/strict';
import { formatSettlementPlanText } from '../../apps/web/src/finance.ts';

const DISCLAIMER = '提示：以上结清方案仅作参考，以实际线下转账并双边确认为准。';

test('formatSettlementPlanText: 空建议返回空字符串且不调用成员名解析', () => {
  let called = 0;
  const text = formatSettlementPlanText({
    bookName: '模拟合租账本',
    suggestions: [],
    memberName: () => { called += 1; return '不应出现'; },
  });
  assert.equal(text, '');
  assert.equal(called, 0);
});

test('formatSettlementPlanText: 多条建议逐条编号并给出付款人、收款人与金额', () => {
  const names: Record<string, string> = { m1: '林清', m2: '许宁', m3: '阿哲' };
  const text = formatSettlementPlanText({
    bookName: '杭州合租账本',
    suggestions: [
      { fromMemberId: 'm1', toMemberId: 'm2', amountFen: '12345' },
      { fromMemberId: 'm3', toMemberId: 'm1', amountFen: '6000' },
      { fromMemberId: 'm2', toMemberId: 'm3', amountFen: '1' },
    ],
    memberName: id => names[id] ?? '历史成员',
  });
  assert.equal(text, [
    '【合记结清方案】杭州合租账本',
    '1. 林清 → 许宁：¥123.45',
    '2. 阿哲 → 林清：¥60.00',
    '3. 许宁 → 阿哲：¥0.01',
    DISCLAIMER,
  ].join('\n'));
  assert.equal(text.split('\n').length, 5);
});

test('formatSettlementPlanText: 超大金额由纯 BigInt 格式化，无浮点误差或科学计数', () => {
  const names: Record<string, string> = { m1: '林清', m2: '许宁' };
  const text = formatSettlementPlanText({
    bookName: '大额核对账本',
    suggestions: [
      { fromMemberId: 'm1', toMemberId: 'm2', amountFen: '300000000000000003' },
      { fromMemberId: 'm2', toMemberId: 'm1', amountFen: '9007199254740993' },
    ],
    memberName: id => names[id] ?? '历史成员',
  });
  assert.ok(text.includes('1. 林清 → 许宁：¥3000000000000000.03'));
  assert.ok(text.includes('2. 许宁 → 林清：¥90071992547409.93'));
  assert.ok(!/[eE]\+|NaN|Infinity|undefined/.test(text));
});

test('formatSettlementPlanText: 缺失或空成员名回退「历史成员」', () => {
  const text = formatSettlementPlanText({
    bookName: '旧账本',
    suggestions: [{ fromMemberId: 'gone-1', toMemberId: 'gone-2', amountFen: '6000' }],
    memberName: id => (id === 'gone-2' ? '' : '历史成员'),
  });
  assert.ok(text.includes('1. 历史成员 → 历史成员：¥60.00'));
});

test('formatSettlementPlanText: 必须附免责提示，且零 URL/ID/token/邮箱/凭据泄露', () => {
  const bookName = '模拟合租账本';
  const text = formatSettlementPlanText({
    bookName,
    suggestions: [{
      fromMemberId: '00000000-0000-4000-8000-000000000101',
      toMemberId: '00000000-0000-4000-8000-000000000102',
      amountFen: '6000',
    }],
    memberName: id => (id.endsWith('101') ? '林清' : '许宁'),
  });
  assert.ok(text.startsWith(`【合记结清方案】${bookName}\n`));
  assert.ok(text.endsWith(DISCLAIMER));
  assert.ok(text.includes('仅作参考，以实际线下转账并双边确认为准'));
  assert.ok(!text.includes('00000000-0000-4000-8000'));
  assert.ok(!/https?:|\/\/|@|token|cookie|Bearer|csrf|secret|password|账本 ID|用户 ID/i.test(text));
  assert.ok(!text.includes('0000000000000000'), '不得写入账本 ID 类长串');
});
