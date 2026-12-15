import test from 'node:test';
import assert from 'node:assert/strict';
import { describeExpenseInvolvement } from '../../apps/web/src/finance.ts';

test('describeExpenseInvolvement: 本人垫付且多人均分（含尾差与大额 BigInt）', () => {
  const result = describeExpenseInvolvement({
    paidByMemberId: 'm1',
    amountFen: '10001',
    shares: [
      { memberId: 'm1', amountFen: '5001' },
      { memberId: 'm2', amountFen: '5000' },
    ],
    isVoided: false,
  }, 'm1');
  assert.deepEqual(result, {
    kind: 'receivable',
    label: '你净应收 ¥50.00',
    detail: '含你承担 ¥50.01',
  });

  const huge = describeExpenseInvolvement({
    paidByMemberId: 'm1',
    amountFen: '300000000000000003',
    shares: [
      { memberId: 'm1', amountFen: '100000000000000001' },
      { memberId: 'm2', amountFen: '100000000000000001' },
      { memberId: 'm3', amountFen: '100000000000000001' },
    ],
    isVoided: false,
  }, 'm1');
  assert.equal(huge.kind, 'receivable');
  assert.equal(huge.label, '你净应收 ¥2000000000000000.02');
  assert.equal(huge.detail, '含你承担 ¥1000000000000000.01');
});

test('describeExpenseInvolvement: 本人垫付但未参与分摊（付款人不必是分摊成员）', () => {
  const result = describeExpenseInvolvement({
    paidByMemberId: 'm1',
    amountFen: '8800',
    shares: [
      { memberId: 'm2', amountFen: '4400' },
      { memberId: 'm3', amountFen: '4400' },
    ],
    isVoided: false,
  }, 'm1');
  assert.deepEqual(result, {
    kind: 'receivable',
    label: '你净应收 ¥88.00',
    detail: '他人全额承担',
  });
});

test('describeExpenseInvolvement: 本人垫付且独自承担', () => {
  const result = describeExpenseInvolvement({
    paidByMemberId: 'm1',
    amountFen: '3500',
    shares: [{ memberId: 'm1', amountFen: '3500' }],
    isVoided: false,
  }, 'm1');
  assert.deepEqual(result, {
    kind: 'self',
    label: '你独自承担',
    detail: '',
  });
});

test('describeExpenseInvolvement: 他人垫付且本人参与或未参与', () => {
  const payable = describeExpenseInvolvement({
    paidByMemberId: 'm2',
    amountFen: '18600',
    shares: [
      { memberId: 'm1', amountFen: '6200' },
      { memberId: 'm2', amountFen: '6200' },
      { memberId: 'm3', amountFen: '6200' },
    ],
    isVoided: false,
  }, 'm1');
  assert.deepEqual(payable, {
    kind: 'payable',
    label: '你应付 ¥62.00',
    detail: '',
  });

  const unrelated = describeExpenseInvolvement({
    paidByMemberId: 'm2',
    amountFen: '12000',
    shares: [
      { memberId: 'm2', amountFen: '6000' },
      { memberId: 'm3', amountFen: '6000' },
    ],
    isVoided: false,
  }, 'm1');
  assert.deepEqual(unrelated, {
    kind: 'unrelated',
    label: '未参与',
    detail: '',
  });
});

test('describeExpenseInvolvement: 已作废记录不展示个人盈亏，空 shares 安全处理', () => {
  const voided = describeExpenseInvolvement({
    paidByMemberId: 'm1',
    amountFen: '5000',
    shares: [{ memberId: 'm2', amountFen: '5000' }],
    isVoided: true,
  }, 'm1');
  assert.deepEqual(voided, {
    kind: 'voided',
    label: '',
    detail: '',
  });

  const emptyShares = describeExpenseInvolvement({
    paidByMemberId: 'm2',
    amountFen: '5000',
    shares: [],
    isVoided: false,
  }, 'm1');
  assert.equal(emptyShares.kind, 'unrelated');
  assert.equal(emptyShares.label, '未参与');
});
