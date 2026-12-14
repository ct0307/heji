import test from 'node:test';
import assert from 'node:assert/strict';
import type { Connection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import {
  BATCH_LIMIT,
  CLEANUP_TARGET_TABLES,
  IMMUTABLE_PROTECTED_TABLES,
  buildCleanupSpecs,
  cleanupExpiredDemoSandboxes,
  mainCleanup,
  parseCleanupArgs,
  runCleanup,
  type CleanupMode,
} from '../../database/scripts/cleanup-expired.ts';

test('清理参数解析默认为只读 plan，禁止同时传 --plan 与 --apply 或未知参数', () => {
  assert.equal(parseCleanupArgs([]).mode, 'plan');
  assert.equal(parseCleanupArgs(['--plan']).mode, 'plan');
  assert.equal(parseCleanupArgs(['--apply']).mode, 'apply');
  assert.throws(() => parseCleanupArgs(['--plan', '--apply']));
  assert.throws(() => parseCleanupArgs(['--force']));
});

test('清理规格严格限定 4 张过期非财务表，绝对不触碰财务事实表与审计表', () => {
  const specs = buildCleanupSpecs();
  assert.equal(BATCH_LIMIT, 1000);
  assert.deepEqual(
    specs.map((s) => s.table),
    ['sessions', 'invitations', 'idempotency_records', 'rate_limits'],
  );

  for (const spec of specs) {
    assert.ok((CLEANUP_TARGET_TABLES as readonly string[]).includes(spec.table));
    assert.match(spec.countSql, new RegExp(`^SELECT COUNT\\(\\*\\) AS total FROM ${spec.table} WHERE `));
    assert.match(spec.deleteSql, new RegExp(`^DELETE FROM ${spec.table} WHERE .+ LIMIT 1000$`));

    for (const protectedTable of IMMUTABLE_PROTECTED_TABLES) {
      assert.equal((spec.table as string) === protectedTable, false);
      assert.equal(spec.countSql.includes(protectedTable), false, `countSql 不得涉及 ${protectedTable}`);
      assert.equal(spec.deleteSql.includes(protectedTable), false, `deleteSql 不得涉及 ${protectedTable}`);
    }
  }

  // invitations 绝不删除已消费记录
  const inviteSpec = specs.find((s) => s.table === 'invitations')!;
  assert.match(inviteSpec.deleteSql, /consumedAt IS NULL/);
  // idempotency_records 保留 14 天
  const idemSpec = specs.find((s) => s.table === 'idempotency_records')!;
  assert.deepEqual(idemSpec.params, [14]);
});

test('plan 模式只读估算不执行任何 DELETE；apply 模式按 LIMIT 1000 分批删除直到不足一批', async () => {
  const executed: Array<{ sql: string; params: unknown[] | undefined }> = [];
  const counts: Record<string, number> = {
    sessions: 2250,
    invitations: 12,
    idempotency_records: 0,
    rate_limits: 1000,
  };
  const remaining: Record<string, number> = { ...counts };

  const fakeDb = {
    async execute(sql: string, params?: unknown[]) {
      executed.push({ sql, params });
      if (sql.startsWith('SELECT COUNT(*) AS total FROM ')) {
        const table = sql.split(' ')[5]!;
        return [[{ total: counts[table] ?? 0 }] as RowDataPacket[], []];
      }
      if (sql.startsWith('DELETE FROM ')) {
        const table = sql.split(' ')[2]!;
        const left = remaining[table] ?? 0;
        const deleted = Math.min(BATCH_LIMIT, left);
        remaining[table] = left - deleted;
        return [{ affectedRows: deleted } as ResultSetHeader, []];
      }
      throw new Error(`Unexpected SQL: ${sql}`);
    },
  } as unknown as Connection;

  // 1. plan 模式：仅执行 4 条 SELECT COUNT(*)，绝不执行 DELETE
  const planReport = await runCleanup(fakeDb, 'plan');
  assert.equal(planReport.mode, 'plan');
  assert.equal(executed.length, 4);
  assert.equal(executed.every((item) => item.sql.startsWith('SELECT COUNT(*)')), true);
  assert.deepEqual(
    planReport.tables.map((t) => ({ table: t.table, estimatedRows: t.estimatedRows, deletedRows: t.deletedRows })),
    [
      { table: 'sessions', estimatedRows: 2250, deletedRows: 0 },
      { table: 'invitations', estimatedRows: 12, deletedRows: 0 },
      { table: 'idempotency_records', estimatedRows: 0, deletedRows: 0 },
      { table: 'rate_limits', estimatedRows: 1000, deletedRows: 0 },
    ],
  );

  // 2. apply 模式：sessions(2250)=3批(1000,1000,250), invitations(12)=1批, idempotency(0)=1批(0), rate_limits(1000)=2批(1000,0)
  executed.length = 0;
  const applyReport = await runCleanup(fakeDb, 'apply');
  assert.equal(applyReport.mode, 'apply');
  assert.equal(executed.every((item) => item.sql.startsWith('DELETE FROM ') && item.sql.endsWith('LIMIT 1000')), true);
  assert.deepEqual(
    applyReport.tables.map((t) => ({ table: t.table, deletedRows: t.deletedRows, batches: t.batches })),
    [
      { table: 'sessions', deletedRows: 2250, batches: 3 },
      { table: 'invitations', deletedRows: 12, batches: 1 },
      { table: 'idempotency_records', deletedRows: 0, batches: 1 },
      { table: 'rate_limits', deletedRows: 1000, batches: 2 },
    ],
  );
  assert.equal(remaining.sessions, 0);
  assert.equal(remaining.invitations, 0);
  assert.equal(remaining.rate_limits, 0);
});

test('runCleanup 拒绝非法模式与越界批次并支持限流间隔与 possiblyRemaining 标记', async () => {
  let dbCalls = 0;
  const fakeDb = {
    async execute() {
      dbCalls++;
      return [{ affectedRows: BATCH_LIMIT } as ResultSetHeader, []];
    },
  } as unknown as Connection;

  await assert.rejects(() => runCleanup(fakeDb, 'invalid' as CleanupMode));
  await assert.rejects(() => runCleanup(fakeDb, 'apply', { maxBatchesPerTable: Number.POSITIVE_INFINITY }));
  await assert.rejects(() => runCleanup(fakeDb, 'apply', { maxBatchesPerTable: 0 }));
  assert.equal(dbCalls, 0);

  const pauses: number[] = [];
  const capped = await runCleanup(fakeDb, 'apply', {
    maxBatchesPerTable: 2,
    batchPauseMs: 50,
    sleep: async (ms) => {
      pauses.push(ms);
    },
  });
  assert.equal(capped.tables.every((t) => t.possiblyRemaining === true && t.batches === 2), true);
  assert.deepEqual(pauses, [50, 50, 50, 50]);
});

test('未授权 --apply 在调用连接工厂前退出', async () => {
  const prevExitCode = process.exitCode;
  let calls = 0;
  try {
    process.exitCode = 0;
    await mainCleanup(['--apply'], {}, {
      config: () => ({ database: 'offline', user: 'test', host: 'offline.invalid', port: 3306, password: '' }),
      createConnection: async () => {
        calls++;
        throw new Error('禁止连接数据库');
      },
    });
    assert.equal(process.exitCode, 1);
    assert.equal(calls, 0);
  } finally {
    process.exitCode = prevExitCode;
  }
});

test('体验清理 apply 缺任一事务方法均在 SQL 前失败，plan 支持只读执行器', async () => {
  let calls = 0;
  const readOnly = {
    async execute() {
      calls++;
      return [[], []];
    },
  } as unknown as Pick<Connection, 'execute'>;
  for (const method of ['beginTransaction', 'commit', 'rollback'] as const) {
    const db: Parameters<typeof cleanupExpiredDemoSandboxes>[0] = {
      ...readOnly, async beginTransaction() {}, async commit() {}, async rollback() {},
    };
    delete db[method];
    await assert.rejects(cleanupExpiredDemoSandboxes(db, 'apply'), /事务/);
    assert.equal(calls, 0);
  }
  await cleanupExpiredDemoSandboxes(readOnly, 'plan');
  assert.equal(calls, 1);
});

test('体验清理跳过整批保留用户，按相同时间的末条 ID 推进并受扫描上限约束', async () => {
  const created_at = new Date('2025-01-01T00:00:00.123Z');
  let scans = 0;
  const removed: unknown[][] = [];
  const db = {
    async beginTransaction() {}, async commit() {}, async rollback() {},
    async execute(sql: string, params: unknown[]) {
      if (sql.includes('FROM users WHERE email LIKE')) {
        scans++;
        assert.match(sql, /ORDER BY created_at ASC, id ASC LIMIT 2 FOR UPDATE/);
        if (scans === 1) return [[{ id: 'a', created_at }, { id: 'b', created_at }], []];
        assert.equal(scans, 2);
        assert.match(sql, /\(createdAt, id\) > \(\?, \?\)/);
        assert.deepEqual(params.slice(2), [created_at, 'b']);
        return [[{ id: 'c', created_at }, { id: 'd', created_at }], []];
      }
      if (sql.startsWith('SELECT id FROM books')) {
        assert.deepEqual(params.slice(0, 2), scans === 1 ? ['a', 'b'] : ['c', 'd']);
        return [scans === 1 ? [] : [{ id: 'book-c' }], []];
      }
      if (sql.startsWith('SELECT id FROM users')) {
        assert.match(sql, /NOT EXISTS \(SELECT 1 FROM books/);
        assert.match(sql, /NOT EXISTS \(SELECT 1 FROM book_members/);
        return [scans === 1 ? [] : [{ id: 'c' }], []];
      }
      if (sql.startsWith('SELECT TABLE_NAME')) return [[], []];
      if (/^DELETE FROM (books|users) /.test(sql)) removed.push(params);
      return [{ affectedRows: 1 }, []];
    },
  } as unknown as Connection;
  const report = await cleanupExpiredDemoSandboxes(db, 'apply', { batchSize: 2, maxBatches: 2 });
  assert.equal(scans, 2);
  assert.equal(report.expiredUsers, 4);
  assert.equal(report.deletedBooks, 1);
  assert.equal(report.deletedUsers, 1);
  assert.deepEqual(removed, [['book-c'], ['c', '%@demo.heji.invalid']]);
});

test('体验清理在执行 SQL 前拒绝非法起始游标', async () => {
  const db = { async execute() { assert.fail('不应执行 SQL'); } } as unknown as Connection;
  for (const startCursor of [
    { createdAt: new Date(NaN), id: 'a' },
    { createdAt: '2025-01-01', id: 'a' },
    { createdAt: new Date(), id: ' ' },
    { createdAt: new Date(), id: 1 },
    null,
  ]) {
    await assert.rejects(cleanupExpiredDemoSandboxes(db, 'plan', { startCursor } as never), /startCursor/);
  }
});

test('体验清理跨轮跳过整批保留关系，清完尾批后回绕', async () => {
  const created_at = new Date('2025-01-01T00:00:00.123Z');
  const removed: unknown[][] = [];
  let scans = 0;
  const db = {
    async beginTransaction() {}, async commit() {}, async rollback() {},
    async execute(sql: string, params: unknown[]) {
      if (sql.includes('FROM users WHERE email LIKE')) {
        scans++;
        assert.match(sql, /ORDER BY created_at ASC, id ASC LIMIT 2 FOR UPDATE/);
        if (scans === 1) {
          assert.equal(params.length, 2);
          return [[{ id: 'a', created_at }, { id: 'b', created_at }], []];
        }
        assert.match(sql, /\(createdAt, id\) > \(\?, \?\)/);
        assert.deepEqual(params.slice(2), [created_at, 'b']);
        return [[{ id: 'c', created_at }], []];
      }
      if (sql.startsWith('SELECT id FROM books')) {
        assert.deepEqual(params.slice(0, -1), scans === 1 ? ['a', 'b'] : ['c']);
        return [scans === 1 ? [] : [{ id: 'book-c' }], []];
      }
      if (sql.startsWith('SELECT id FROM users')) {
        assert.match(sql, /NOT EXISTS \(SELECT 1 FROM book_members/);
        return [scans === 1 ? [] : [{ id: 'c' }], []];
      }
      if (sql.startsWith('SELECT TABLE_NAME')) return [[], []];
      assert.equal(scans, 2);
      if (/^DELETE FROM (books|users) /.test(sql)) removed.push(params);
      return [{ affectedRows: 1 }, []];
    },
  } as unknown as Connection;
  const options = { batchSize: 2, maxBatches: 1 };
  const r1 = await cleanupExpiredDemoSandboxes(db, 'apply', options);
  assert.equal(scans, 1);
  assert.equal(r1.deletedUsers, 0);
  assert.deepEqual(r1.nextCursor, { createdAt: created_at, id: 'b' });
  const r2 = await cleanupExpiredDemoSandboxes(db, 'apply', { ...options, startCursor: r1.nextCursor });
  assert.equal(scans, 2);
  assert.equal(r2.deletedBooks, 1);
  assert.equal(r2.deletedUsers, 1);
  assert.deepEqual(removed, [['book-c'], ['c', '%@demo.heji.invalid']]);
  assert.equal(r2.nextCursor, undefined);
});

test('体验清理第二批删除失败只回滚该批，保留首批提交并停止后续扫描', async () => {
  const events: string[] = [];
  const committed: string[] = [];
  const pending: string[] = [];
  let batch = 0;
  const db = {
    async beginTransaction() { events.push('begin'); batch++; },
    async commit() { events.push('commit'); committed.push(...pending.splice(0)); },
    async rollback() { events.push('rollback'); pending.length = 0; },
    async execute(sql: string, params: unknown[]) {
      const id = String(batch);
      if (sql.includes('FROM users WHERE email LIKE')) {
        events.push('scan');
        return [[{ id, created_at: new Date(0) }], []];
      }
      if (sql.startsWith('SELECT id FROM books')) {
        events.push('books');
        return [[], []];
      }
      if (sql.startsWith('SELECT id FROM users')) {
        events.push('recheck');
        return [[{ id }], []];
      }
      const table = /^DELETE FROM (\w+)/.exec(sql)?.[1];
      assert.ok(table);
      assert.equal(params[0], id);
      events.push('delete ' + table);
      if (batch === 2 && table === 'idempotency_records') throw new Error('模拟删除失败');
      pending.push(id + '/' + table);
      return [{ affectedRows: 1 }, []];
    },
  } as unknown as Connection;
  await assert.rejects(cleanupExpiredDemoSandboxes(db, 'apply', { batchSize: 1, maxBatches: 3 }), /模拟删除失败/);
  const prefix = ['begin', 'scan', 'books', 'recheck', 'delete sessions', 'delete idempotency_records'];
  assert.deepEqual(events, [...prefix, 'delete users', 'commit', ...prefix, 'rollback']);
  assert.deepEqual(committed, ['1/sessions', '1/idempotency_records', '1/users']);
  assert.deepEqual(pending, []);
});
