import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildCsvFilename,
  buildExpensesCsv,
  escapeCsvCell,
  summarizeBalanceConservation,
} from '../../apps/web/src/export-statement.ts';
import type { BalanceDto, ExpenseDto, MemberDto } from '../../packages/contracts/src/index.ts';

test('escapeCsvCell 严防公式注入并遵循 RFC 4180 转义', () => {
  assert.equal(escapeCsvCell('普通午餐'), '普通午餐');
  assert.equal(escapeCsvCell('=1+1'), "'=1+1");
  assert.equal(escapeCsvCell('+SUM(A1:A2)'), "'+SUM(A1:A2)");
  assert.equal(escapeCsvCell('-100'), "'-100");
  assert.equal(escapeCsvCell('@cmd'), "'@cmd");
  assert.equal(escapeCsvCell('\t=1+1'), "'\t=1+1");
  assert.equal(escapeCsvCell(' \t=1+1'), "' \t=1+1");
  assert.equal(escapeCsvCell('  \r=1+1'), '"\'  \r=1+1"');
  assert.equal(escapeCsvCell(' \n+SUM(1,2)'), '"\' \n+SUM(1,2)"');
  assert.equal(escapeCsvCell(' \t -1'), "' \t -1");
  assert.equal(escapeCsvCell(' \r\n\t @A1'), '"\' \r\n\t @A1"');
  assert.equal(escapeCsvCell('\r=1+1'), '"\'\r=1+1"');
  assert.equal(escapeCsvCell('\n=1+1'), '"\'\n=1+1"');
  assert.equal(escapeCsvCell(' =1+1'), "' =1+1");
  assert.equal(escapeCsvCell('  +SUM(1,2)'), '"\'  +SUM(1,2)"');
  assert.equal(escapeCsvCell('含,逗号和"引号"'), '"含,逗号和""引号"""');
  assert.equal(escapeCsvCell('=cmd|" /C calc"!A0'), '"\'=cmd|"" /C calc""!A0"');
});

test('buildExpensesCsv 输出 UTF-8 BOM、表头元数据、hasMore 截断警示且不泄露凭据', () => {
  const members: MemberDto[] = [
    { id: 'm1', userId: 'u1', displayName: '=恶意昵称', status: 'ACTIVE' },
    { id: 'm2', userId: 'u2', displayName: '林清', status: 'ACTIVE' },
  ];
  const rows: ExpenseDto[] = [
    {
      id: 'e1',
      bookId: 'b1',
      createdByMemberId: 'm1',
      paidByMemberId: 'm1',
      amountFen: '10001',
      splitMode: 'EQUAL',
      shares: [
        { memberId: 'm1', amountFen: '5001' },
        { memberId: 'm2', amountFen: '5000' },
      ],
      category: 'FOOD',
      occurredOn: '2026-12-10',
      note: '=HYPERLINK("http://evil.example","点击")',
      revision: '2',
      etag: '"e1:2"',
      isVoided: false,
      changedByMemberId: 'm1',
      createdAt: '2026-12-10T12:00:00Z',
    },
  ];

  const csvMore = buildExpensesCsv({
    bookName: '@危险账本,测试',
    members,
    rows,
    filter: { category: 'FOOD', from: '2026-12-01', to: '2026-12-14' },
    hasMore: true,
    exportedAt: new Date('2026-12-14T06:00:00Z'),
  });

  assert.equal(csvMore.startsWith('\uFEFF'), true);
  assert.match(csvMore, /"'@危险账本,测试"/);
  assert.match(csvMore, /2026-12-14T06:00:00\.000Z/);
  assert.match(csvMore, /餐饮/);
  assert.match(csvMore, /2026-12-01 至 2026-12-14/);
  assert.match(csvMore, /已加载 1 笔（仅含当前已加载分页，仍有未加载历史记录，非全库导出）/);
  assert.match(csvMore, /"'=HYPERLINK\(""http:\/\/evil\.example"",""点击""\)"/);
  assert.match(csvMore, /'=恶意昵称/);
  assert.match(csvMore, /100\.01/);

  const csvFull = buildExpensesCsv({
    bookName: '家庭账本',
    members,
    rows,
    filter: { category: '', from: '', to: '' },
    hasMore: false,
    exportedAt: new Date('2026-12-14T06:00:00Z'),
  });
  assert.match(csvFull, /当前筛选条件已全部加载/);
  assert.doesNotMatch(csvFull, /heji_sid|cookie|token/i);

  assert.equal(buildCsvFilename('家庭/旅行:账本*?', new Date('2026-12-14T06:00:00Z')), '合记-家庭_旅行_账本-2026-12-14.csv');
});

test('summarizeBalanceConservation 使用 BigInt 汇总全账本余额并验证 0.00 守恒', () => {
  const balances: BalanceDto[] = [
    { memberId: 'm1', paidFen: '10001', shareFen: '5001', incomingFen: '0', outgoingFen: '0', balanceFen: '5000' },
    { memberId: 'm2', paidFen: '0', shareFen: '5000', incomingFen: '0', outgoingFen: '0', balanceFen: '-5000' },
  ];
  const summary = summarizeBalanceConservation(balances);
  assert.equal(summary.paidFen, '10001');
  assert.equal(summary.shareFen, '10001');
  assert.equal(summary.balanceFen, '0');
  assert.equal(summary.isConserved, true);

  const mismatched = summarizeBalanceConservation([
    { memberId: 'm1', paidFen: '10000', shareFen: '5000', incomingFen: '0', outgoingFen: '0', balanceFen: '0' },
  ]);
  assert.equal(mismatched.isConserved, false);
});
