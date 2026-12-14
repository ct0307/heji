import test from 'node:test';
import assert from 'node:assert/strict';
import type { Connection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import {
  BATCH_LIMIT,
  CLEANUP_TARGET_TABLES,
  IMMUTABLE_PROTECTED_TABLES,
  buildCleanupSpecs,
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

  const prevExitCode = process.exitCode;
  await mainCleanup(['--apply'], { DB_NAME: 'heji_dev', DB_USER: 'root' });
  assert.equal(process.exitCode, 1);
  process.exitCode = prevExitCode;
});
