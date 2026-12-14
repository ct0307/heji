import mysql from 'mysql2/promise';
import type { Connection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { databaseConfig } from '../../apps/api/src/shared/database.ts';

export const BATCH_LIMIT = 1000;

export const CLEANUP_TARGET_TABLES = [
  'sessions',
  'invitations',
  'idempotency_records',
  'rate_limits',
] as const;

export const IMMUTABLE_PROTECTED_TABLES = [
  'users',
  'books',
  'book_members',
  'expenses',
  'expense_versions',
  'expense_shares',
  'transfer_requests',
  'confirmed_transfers',
  'audit_events',
  'financial_audit_details',
  'book_member_summaries',
  'book_category_summaries',
  'settlement_windows',
] as const;

export type CleanupTargetTable = (typeof CLEANUP_TARGET_TABLES)[number];
export type CleanupMode = 'plan' | 'apply';

export interface CleanupPolicyOptions {
  idempotencyRetentionDays?: number | undefined;
  rateLimitRetentionSeconds?: number | undefined;
  maxBatchesPerTable?: number | undefined;
}

export interface CleanupSpec {
  table: CleanupTargetTable;
  retention: string;
  countSql: string;
  deleteSql: string;
  params: readonly number[];
}

export interface CleanupTableReport {
  table: CleanupTargetTable;
  retention: string;
  estimatedRows: number | null;
  deletedRows: number;
  batches: number;
}

export interface CleanupReport {
  mode: CleanupMode;
  batchLimit: number;
  tables: CleanupTableReport[];
}

export function parseCleanupArgs(args: readonly string[]): { mode: CleanupMode } {
  let hasPlan = false;
  let hasApply = false;
  for (const arg of args) {
    if (arg === '--plan') {
      hasPlan = true;
    } else if (arg === '--apply') {
      hasApply = true;
    } else {
      throw new Error(`未知参数: ${arg}`);
    }
  }
  if (hasPlan && hasApply) {
    throw new Error('不能同时指定 --plan 与 --apply');
  }
  return { mode: hasApply ? 'apply' : 'plan' };
}

export function buildCleanupSpecs(options: CleanupPolicyOptions = {}): CleanupSpec[] {
  const idempotencyDays = options.idempotencyRetentionDays ?? 14;
  const rateLimitSeconds = options.rateLimitRetentionSeconds ?? 86400;

  if (!Number.isInteger(idempotencyDays) || idempotencyDays < 1 || idempotencyDays > 3650) {
    throw new Error('idempotencyRetentionDays 须为 1 至 3650 的整数');
  }
  if (!Number.isInteger(rateLimitSeconds) || rateLimitSeconds < 60 || rateLimitSeconds > 31536000) {
    throw new Error('rateLimitRetentionSeconds 须为 60 至 31536000 的整数');
  }

  return [
    {
      table: 'sessions',
      retention: '空闲过期或超过绝对有效期（expiresAt <= UTC_TIMESTAMP(3) 或 absoluteExpiresAt <= UTC_TIMESTAMP(3)）',
      countSql: 'SELECT COUNT(*) AS total FROM sessions WHERE expiresAt <= UTC_TIMESTAMP(3) OR absoluteExpiresAt <= UTC_TIMESTAMP(3)',
      deleteSql: `DELETE FROM sessions WHERE expiresAt <= UTC_TIMESTAMP(3) OR absoluteExpiresAt <= UTC_TIMESTAMP(3) LIMIT ${BATCH_LIMIT}`,
      params: [],
    },
    {
      table: 'invitations',
      retention: '未消费且已过期或已撤销（consumedAt IS NULL AND (expiresAt <= UTC_TIMESTAMP(3) OR revokedAt IS NOT NULL)）',
      countSql: 'SELECT COUNT(*) AS total FROM invitations WHERE consumedAt IS NULL AND (expiresAt <= UTC_TIMESTAMP(3) OR revokedAt IS NOT NULL)',
      deleteSql: `DELETE FROM invitations WHERE consumedAt IS NULL AND (expiresAt <= UTC_TIMESTAMP(3) OR revokedAt IS NOT NULL) LIMIT ${BATCH_LIMIT}`,
      params: [],
    },
    {
      table: 'idempotency_records',
      retention: `超过 ${idempotencyDays} 天的幂等响应记录（仅影响过期重试缓存，不影响账本/支出/转账事实）`,
      countSql: 'SELECT COUNT(*) AS total FROM idempotency_records WHERE createdAt < DATE_SUB(UTC_TIMESTAMP(3), INTERVAL ? DAY)',
      deleteSql: `DELETE FROM idempotency_records WHERE createdAt < DATE_SUB(UTC_TIMESTAMP(3), INTERVAL ? DAY) LIMIT ${BATCH_LIMIT}`,
      params: [idempotencyDays],
    },
    {
      table: 'rate_limits',
      retention: `窗口早于 ${rateLimitSeconds} 秒的限流计数器`,
      countSql: 'SELECT COUNT(*) AS total FROM rate_limits WHERE windowStartedAt < DATE_SUB(UTC_TIMESTAMP(3), INTERVAL ? SECOND)',
      deleteSql: `DELETE FROM rate_limits WHERE windowStartedAt < DATE_SUB(UTC_TIMESTAMP(3), INTERVAL ? SECOND) LIMIT ${BATCH_LIMIT}`,
      params: [rateLimitSeconds],
    },
  ];
}

export async function runCleanup(
  db: Pick<Connection, 'execute'>,
  mode: CleanupMode,
  options: CleanupPolicyOptions = {},
): Promise<CleanupReport> {
  const specs = buildCleanupSpecs(options);
  const maxBatches = options.maxBatchesPerTable ?? 10000;
  const tables: CleanupTableReport[] = [];

  for (const spec of specs) {
    if (mode === 'plan') {
      const [rows] = await db.execute<RowDataPacket[]>(spec.countSql, [...spec.params]);
      tables.push({
        table: spec.table,
        retention: spec.retention,
        estimatedRows: Number(rows[0]?.total ?? 0),
        deletedRows: 0,
        batches: 0,
      });
      continue;
    }

    let deletedRows = 0;
    let batches = 0;
    while (batches < maxBatches) {
      const [result] = await db.execute<ResultSetHeader>(spec.deleteSql, [...spec.params]);
      const affected = Number(result.affectedRows ?? 0);
      batches++;
      deletedRows += affected;
      if (affected < BATCH_LIMIT) break;
    }
    tables.push({
      table: spec.table,
      retention: spec.retention,
      estimatedRows: null,
      deletedRows,
      batches,
    });
  }

  return { mode, batchLimit: BATCH_LIMIT, tables };
}

export async function mainCleanup(args = process.argv.slice(2)): Promise<void> {
  let db: Connection | undefined;
  try {
    const { mode } = parseCleanupArgs(args);
    const config = databaseConfig();
    if (!config) {
      if (mode === 'apply') {
        console.error('执行清理需要有效的数据库配置（DB_NAME/DB_USER）。');
        process.exitCode = 1;
        return;
      }
      const specs = buildCleanupSpecs();
      console.log(JSON.stringify({
        mode: 'plan',
        batchLimit: BATCH_LIMIT,
        databaseConnected: false,
        note: '未配置 DB_NAME，仅输出保留策略；未连接数据库或执行 SQL。',
        tables: specs.map((s) => ({ table: s.table, retention: s.retention, estimatedRows: null })),
      }, null, 2));
      return;
    }

    db = await mysql.createConnection({
      ...config,
      timezone: 'Z',
      multipleStatements: false,
    });
    const report = await runCleanup(db, mode);
    console.log(JSON.stringify({
      ...report,
      databaseConnected: true,
    }, null, 2));
  } catch (error) {
    const code = (error as { code?: unknown }).code;
    console.error(typeof code === 'string' && /^ER_[A-Z0-9_]+$/.test(code)
      ? `清理脚本停止，数据库错误码：${code}`
      : `清理脚本停止：${error instanceof Error ? error.message : '参数或配置无效'}`);
    process.exitCode = 1;
  } finally {
    await db?.end();
  }
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  await mainCleanup();
}
