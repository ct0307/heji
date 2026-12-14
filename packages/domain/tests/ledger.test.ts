import test from 'node:test';
import assert from 'node:assert/strict';
import { parseYuan, parseFen, formatYuan, splitEqual, splitCustom, splitByWeights, splitByPercentages, calculateBalances, suggestSettlements } from '../src/ledger.ts';

test('累计欠款超过单笔上限时，结清建议拆分为可登记金额且守恒',()=>{
  const result=suggestSettlements([{memberId:'a',balanceFen:-100000001n},{memberId:'b',balanceFen:100000001n}]);
  assert.deepEqual(result,[{fromMemberId:'a',toMemberId:'b',amountFen:100000000n},{fromMemberId:'a',toMemberId:'b',amountFen:1n}]);
  for(const row of result)assert.equal(parseFen(row.amountFen.toString()),row.amountFen);
});

test('元字符串精确转换，拒绝浮点、科学计数及越界输入', () => {
  assert.equal(parseYuan('100.01'), 10001n);
  assert.equal(parseYuan('0.01'), 1n);
  for (const value of ['0', '-1', '1e3', '1,000', '01', '1.001', ' 1', '1000000.01', '']) {
    assert.throws(() => parseYuan(value));
  }
  assert.equal(parseYuan('1000000.00'), 100000000n);
  assert.equal(parseFen('10001'), 10001n);
  for (const value of ['01', '1.0', '-1', '0']) assert.throws(() => parseFen(value));
  assert.equal(formatYuan(-10001n), '-100.01');
});

test('均分按稳定成员ID分配尾差，输入顺序不影响结果', () => {
  assert.deepEqual(splitEqual(10001n, ['c', 'a', 'b']), [
    { memberId: 'a', amountFen: 3334n }, { memberId: 'b', amountFen: 3334n }, { memberId: 'c', amountFen: 3333n },
  ]);
  assert.deepEqual(splitEqual(1n, ['c', 'b', 'a']).map(x => x.amountFen), [1n, 0n, 0n]);
  assert.throws(() => splitEqual(100n, []));
  assert.throws(() => splitEqual(100n, ['a', 'a']));
  assert.throws(() => splitEqual(0n, ['a']));
});

test('指定金额可含零份额，但成员唯一、份额非负且金额守恒', () => {
  assert.deepEqual(splitCustom(1n, [{ memberId: 'a', amountFen: 1n }, { memberId: 'b', amountFen: 0n }]).map(x=>x.amountFen), [1n, 0n]);
  assert.throws(() => splitCustom(100n, [{ memberId: 'a', amountFen: 99n }]));
  assert.throws(() => splitCustom(100n, [{ memberId: 'a', amountFen: -1n }, { memberId: 'b', amountFen: 101n }]));
  assert.throws(() => splitCustom(100n, [{ memberId: 'a', amountFen: 50n }, { memberId: 'a', amountFen: 50n }]));
});

const expense = (amount: bigint) => ({ paidBy: 'a', amountFen: amount, shares: splitEqual(amount, ['a', 'b']) });
test('已确认转账独立于支出修改，旧转账保留后仅产生新增欠款', () => {
  const paid = [{ fromMemberId: 'b', toMemberId: 'a', amountFen: 5000n }];
  assert.deepEqual(calculateBalances(['a', 'b'], [expense(10000n)], paid).map(x=>x.balanceFen), [0n, 0n]);
  assert.deepEqual(calculateBalances(['a', 'b'], [expense(12000n)], paid).map(x=>x.balanceFen), [1000n, -1000n]);
  assert.deepEqual(calculateBalances(['a', 'b'], [expense(10000n)], []).map(x=>x.balanceFen), [5000n, -5000n]);
});

test('反向确认冲正抵消原转账，消费统计保持不变', () => {
  const rows = calculateBalances(['a', 'b'], [expense(10000n)], [
    { fromMemberId: 'b', toMemberId: 'a', amountFen: 5000n },
    { fromMemberId: 'a', toMemberId: 'b', amountFen: 5000n },
  ]);
  assert.deepEqual(rows.map(x=>x.balanceFen), [5000n, -5000n]);
  assert.equal(rows.reduce((s,x)=>s+x.shareFen,0n),10000n);
  assert.throws(() => calculateBalances(['a'], [expense(10000n)], []));
  assert.throws(() => calculateBalances(['a','b'], [], [{fromMemberId:'a',toMemberId:'a',amountFen:1n}]));
});

test('结算建议确定且守恒，不能接收不平衡快照', () => {
  const rows = [{memberId:'c',balanceFen:-47600n},{memberId:'a',balanceFen:68000n},{memberId:'b',balanceFen:-20400n}];
  assert.deepEqual(suggestSettlements(rows), [
    {fromMemberId:'b',toMemberId:'a',amountFen:20400n},
    {fromMemberId:'c',toMemberId:'a',amountFen:47600n},
  ]);
  assert.deepEqual(suggestSettlements([...rows].reverse()), suggestSettlements(rows));
  assert.throws(()=>suggestSettlements([{memberId:'a',balanceFen:1n}]));
});

test('固定种子10000组性质检查：均分守恒，建议执行后余额全零', () => {
  let seed=20261117;
  const random=()=>{ seed=(Math.imul(seed,1664525)+1013904223)>>>0; return seed; };
  for(let i=0;i<10000;i++) {
    const ids=Array.from({length:1+random()%30},(_,j)=>`m${String(j).padStart(2,'0')}`);
    const total=BigInt(1+random()%100000000);
    const shares=splitEqual(total,[...ids].reverse());
    assert.equal(shares.reduce((sum,x)=>sum+x.amountFen,0n),total,`种子20261117，案例${i}`);
    assert.ok(shares.every(x=>x.amountFen>=0n));
    const costs=[{paidBy:ids[0]!,amountFen:total,shares}];
    const rows=calculateBalances(ids,costs,[]);
    const settled=calculateBalances(ids,costs,suggestSettlements(rows));
    assert.ok(settled.every(x=>x.balanceFen===0n),`种子20261117，案例${i}`);
  }
});

test('按份数/权重分摊支持小数权重、零权重且最大余数法按成员ID字典序破平局', () => {
  // 100 分，份数 1 : 1 : 1 -> 33.333... 余数全相等，按 memberId 字典序给 'a'
  assert.deepEqual(
    splitByWeights(100n, [
      { memberId: 'c', weight: '1' },
      { memberId: 'a', weight: 1n },
      { memberId: 'b', weight: '1.0' },
    ]),
    [
      { memberId: 'a', amountFen: 34n },
      { memberId: 'b', amountFen: 33n },
      { memberId: 'c', amountFen: 33n },
    ],
  );

  // 小数权重 1.5 : 0.5 : 0 -> 总权重 2，0 权重恒得 0 分
  assert.deepEqual(
    splitByWeights(101n, [
      { memberId: 'b', weight: '0.5' },
      { memberId: 'c', weight: '0' },
      { memberId: 'a', weight: '1.5' },
    ]),
    [
      { memberId: 'a', amountFen: 76n },
      { memberId: 'b', amountFen: 25n },
      { memberId: 'c', amountFen: 0n },
    ],
  );

  // 拒绝全 0、负值、过多小数、科学计数法、重复成员
  assert.throws(() => splitByWeights(100n, [{ memberId: 'a', weight: 0n }, { memberId: 'b', weight: '0' }]));
  assert.throws(() => splitByWeights(100n, [{ memberId: 'a', weight: '-1' }, { memberId: 'b', weight: '2' }]));
  assert.throws(() => splitByWeights(100n, [{ memberId: 'a', weight: '1.2345' }]));
  assert.throws(() => splitByWeights(100n, [{ memberId: 'a', weight: '1e2' }]));
  assert.throws(() => splitByWeights(100n, [{ memberId: 'a', weight: '1' }, { memberId: 'a', weight: '2' }]));
});

test('按百分比分摊严格校验合计 100.00%，最大余数法守恒且支持 0%', () => {
  assert.deepEqual(
    splitByPercentages(10001n, [
      { memberId: 'b', percent: '33.33' },
      { memberId: 'a', percent: '33.34' },
      { memberId: 'c', percent: '33.33' },
    ]),
    [
      { memberId: 'a', amountFen: 3335n },
      { memberId: 'b', amountFen: 3333n },
      { memberId: 'c', amountFen: 3333n },
    ],
  );

  assert.deepEqual(
    splitByPercentages(101n, [
      { memberId: 'a', percent: '0' },
      { memberId: 'b', percent: '50.00' },
      { memberId: 'c', percent: '50' },
    ]),
    [
      { memberId: 'a', amountFen: 0n },
      { memberId: 'b', amountFen: 51n },
      { memberId: 'c', amountFen: 50n },
    ],
  );

  assert.deepEqual(
    splitByWeights(1n, [{ memberId: 'a', weight: '1' }, { memberId: 'b', weight: '2' }]),
    [{ memberId: 'a', amountFen: 0n }, { memberId: 'b', amountFen: 1n }],
  );
  assert.deepEqual(
    splitByWeights(2n, [{ memberId: 'a', weight: '1' }, { memberId: 'b', weight: '3' }]),
    [{ memberId: 'a', amountFen: 1n }, { memberId: 'b', amountFen: 1n }],
  );
  assert.deepEqual(
    splitByWeights(7n, [{ memberId: 'a', weight: '1' }, { memberId: 'b', weight: '2' }]),
    [{ memberId: 'a', amountFen: 2n }, { memberId: 'b', amountFen: 5n }],
  );

  assert.throws(() => splitByPercentages(100n, [{ memberId: 'a', percent: '99.99' }]));
  assert.throws(() => splitByPercentages(100n, [{ memberId: 'a', percent: '50' }, { memberId: 'b', percent: '50.01' }]));
  assert.throws(() => splitByPercentages(100n, [{ memberId: 'a', percent: '33.333' }, { memberId: 'b', percent: '66.667' }]));
  assert.throws(() => splitByPercentages(100n, [{ memberId: 'a', percent: '-10' }, { memberId: 'b', percent: '110' }]));
});

test('固定种子10000组随机性质检查：权重与百分比分摊守恒、非负、零权重得零且结算归零', () => {
  let seed = 20261214;
  const random = () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed;
  };
  const formatBp = (bp: bigint) => `${bp / 100n}.${String(bp % 100n).padStart(2, '0')}`;

  for (let i = 0; i < 10000; i++) {
    const n = 1 + (random() % 15);
    const ids = Array.from({ length: n }, (_, j) => `m${String(j).padStart(2, '0')}`);
    const total = BigInt(1 + (random() % 100000000));

    // 随机权重（含 0 权重与小数权重）
    const weights = ids.map((memberId, idx) => {
      const raw = idx === 0 && n > 1 && random() % 3 === 0 ? 0 : (random() % 5000);
      const text = `${Math.floor(raw / 100)}.${String(raw % 100).padStart(2, '0')}`;
      return { memberId, weight: raw === 0 ? '0' : text, isZero: raw === 0 };
    });
    if (weights.every((w) => w.isZero)) weights[0] = { memberId: ids[0]!, weight: '1', isZero: false };

    const reversedWeights = [...weights].reverse().map(({ memberId, weight }) => ({ memberId, weight }));
    const wShares = splitByWeights(total, weights.map(({ memberId, weight }) => ({ memberId, weight })));
    assert.deepEqual(splitByWeights(total, reversedWeights), wShares);
    assert.equal(wShares.reduce((s, x) => s + x.amountFen, 0n), total);
    assert.ok(wShares.every((x) => x.amountFen >= 0n));
    for (const w of weights) {
      if (w.isZero) assert.equal(wShares.find((s) => s.memberId === w.memberId)?.amountFen, 0n);
    }

    // 随机百分比（合计严格 10000 bp）
    let remainingBp = 10000n;
    const percents = ids.map((memberId, idx) => {
      if (idx === ids.length - 1) {
        return { memberId, bp: remainingBp, percent: formatBp(remainingBp) };
      }
      const maxSlice = Number(remainingBp);
      const bp = maxSlice === 0 ? 0n : BigInt(random() % (maxSlice + 1));
      remainingBp -= bp;
      return { memberId, bp, percent: formatBp(bp) };
    });
    const pShares = splitByPercentages(total, percents.map(({ memberId, percent }) => ({ memberId, percent })));
    assert.deepEqual(
      splitByPercentages(total, [...percents].reverse().map(({ memberId, percent }) => ({ memberId, percent }))),
      pShares,
    );
    assert.equal(pShares.reduce((s, x) => s + x.amountFen, 0n), total);
    assert.ok(pShares.every((x) => x.amountFen >= 0n));
    for (const p of percents) {
      if (p.bp === 0n) assert.equal(pShares.find((s) => s.memberId === p.memberId)?.amountFen, 0n);
    }

    const settledWeights = calculateBalances(
      ids,
      [{ paidBy: ids[0]!, amountFen: total, shares: wShares }],
      suggestSettlements(calculateBalances(ids, [{ paidBy: ids[0]!, amountFen: total, shares: wShares }], [])),
    );
    assert.ok(settledWeights.every((x) => x.balanceFen === 0n));

    const settled = calculateBalances(
      ids,
      [{ paidBy: ids[0]!, amountFen: total, shares: pShares }],
      suggestSettlements(calculateBalances(ids, [{ paidBy: ids[0]!, amountFen: total, shares: pShares }], [])),
    );
    assert.ok(settled.every((x) => x.balanceFen === 0n));
  }
});
