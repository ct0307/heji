import mysql from 'mysql2/promise';
import type { Connection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { databaseConfig } from '../../apps/api/src/shared/database.ts';

export const BATCH_LIMIT = 1000;
export const DEMO_EMAIL_DOMAIN = '@demo.heji.invalid';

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
  batchPauseMs?: number | undefined;
  sleep?: ((ms: number) => Promise<void>) | undefined;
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
  possiblyRemaining: boolean;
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
      throw new Error('存在不支持的命令行参数，仅支持 --plan 或 --apply');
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
  if (mode !== 'plan' && mode !== 'apply') {
    throw new Error('清理模式须严格为 plan 或 apply');
  }
  const specs = buildCleanupSpecs(options);
  const maxBatches = options.maxBatchesPerTable ?? 10000;
  if (!Number.isInteger(maxBatches) || maxBatches < 1 || maxBatches > 100000) {
    throw new Error('maxBatchesPerTable 须为 1 至 100000 的整数');
  }
  const batchPauseMs = options.batchPauseMs ?? 0;
  if (!Number.isInteger(batchPauseMs) || batchPauseMs < 0 || batchPauseMs > 60000) {
    throw new Error('batchPauseMs 须为 0 至 60000 的整数');
  }
  const sleep = options.sleep ?? ((ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms)));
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
        possiblyRemaining: false,
      });
      continue;
    }

    if (mode !== 'apply') {
      throw new Error('清理模式须严格为 plan 或 apply');
    }

    let deletedRows = 0;
    let batches = 0;
    let lastAffected = 0;
    while (batches < maxBatches) {
      const [result] = await db.execute<ResultSetHeader>(spec.deleteSql, [...spec.params]);
      lastAffected = Number(result.affectedRows ?? 0);
      batches++;
      deletedRows += lastAffected;
      if (lastAffected < BATCH_LIMIT) break;
      if (batches < maxBatches && batchPauseMs > 0) {
        await sleep(batchPauseMs);
      }
    }
    tables.push({
      table: spec.table,
      retention: spec.retention,
      estimatedRows: null,
      deletedRows,
      batches,
      possiblyRemaining: batches >= maxBatches && lastAffected >= BATCH_LIMIT,
    });
  }

  return { mode, batchLimit: BATCH_LIMIT, tables };
}

export type DemoCleanupCursor = { createdAt: Date; id: string };

export interface DemoCleanupOptions {
  startCursor?: DemoCleanupCursor | undefined;
  demoRetentionMinutes?: number | undefined;
  batchSize?: number | undefined;
  maxBatches?: number | undefined;
}

export interface DemoCleanupReport {
  /** 满批触及扫描上限时传给下一轮的 startCursor，缺省时从头扫描。 */
  nextCursor?: DemoCleanupCursor;
  mode: CleanupMode;
  retentionMinutes: number;
  expiredUsers: number;
  expiredBooks: number;
  deletedUsers: number;
  deletedBooks: number;
}

const OPTIONAL_DEMO_BOOK_TABLES = [
  'settlement_windows',
  'finance_member_totals',
  'finance_daily_members',
  'finance_daily_categories',
] as const;

export async function cleanupExpiredDemoSandboxes(
  db: Pick<Connection, 'execute'> & Partial<Pick<Connection, 'beginTransaction' | 'commit' | 'rollback'>>,
  mode: CleanupMode,
  options: DemoCleanupOptions = {},
): Promise<DemoCleanupReport> {
  if (mode !== 'plan' && mode !== 'apply') {
    throw new Error('清理模式须严格为 plan 或 apply');
  }
  const retentionMinutes = options.demoRetentionMinutes ?? 120;
  const batchSize = options.batchSize ?? 100;
  const maxBatches = options.maxBatches ?? 100;
  if (!Number.isInteger(maxBatches) || maxBatches < 1 || maxBatches > 10000) {
    throw new Error('maxBatches 须为 1 至 10000 的整数');
  }
  if (!Number.isInteger(retentionMinutes) || retentionMinutes < 1 || retentionMinutes > 10080) {
    throw new Error('demoRetentionMinutes 须为 1 至 10080 的整数');
  }
  if (!Number.isInteger(batchSize) || batchSize < 1 || batchSize > 500) {
    throw new Error('batchSize 须为 1 至 500 的整数');
  }

  let cursor = options.startCursor;
  if (cursor !== undefined && (
    !(cursor?.createdAt instanceof Date) || !Number.isFinite(cursor.createdAt.getTime()) ||
    typeof cursor.id !== 'string' || cursor.id.trim().length === 0
  )) {
    throw new Error('startCursor 须包含有效的 Date 类型 createdAt 和非空字符串 id');
  }

  const emailPattern = `%${DEMO_EMAIL_DOMAIN}`;

  const report: DemoCleanupReport = {
    mode, retentionMinutes, expiredUsers: 0, expiredBooks: 0, deletedUsers: 0, deletedBooks: 0,
  };
  const lock = mode === 'apply' ? ' FOR UPDATE' : '';

  async function scanBatch(): Promise<number> {
    // 以扫描到的末行推进，即便整批用户仍有关联也不会反复扫描这一页。
    const [userRows] = await db.execute<RowDataPacket[]>(
      `SELECT id, createdAt AS created_at FROM users WHERE email LIKE ?
       AND createdAt < DATE_SUB(UTC_TIMESTAMP(3), INTERVAL ? MINUTE)
       ${cursor ? 'AND (createdAt, id) > (?, ?)' : ''}
       ORDER BY created_at ASC, id ASC LIMIT ${batchSize}${lock}`,
      [emailPattern, retentionMinutes, ...(cursor ? [cursor.createdAt, cursor.id] : [])],
    );
    const last = userRows.at(-1);
    if (!last) return 0;
    cursor = { createdAt: last.created_at, id: String(last.id) };
    const userIds = userRows.map((row) => String(row.id));

    const userPlaceholders = userIds.map(() => '?').join(',');
    const [bookRows] = await db.execute<RowDataPacket[]>(
      `SELECT id FROM books WHERE createdByUserId IN (${userPlaceholders})
       AND NOT EXISTS (
         SELECT 1 FROM book_members bm JOIN users u ON u.id = bm.userId
         WHERE bm.bookId = books.id AND u.email NOT LIKE ?
       )${lock}`,
      [...userIds, emailPattern],
    );
    const bookIds = bookRows.map((row) => String(row.id));
    report.expiredUsers += userIds.length;
    report.expiredBooks += bookIds.length;
    if (mode === 'plan') return userIds.length;

    if (bookIds.length > 0) {
      const bookPlaceholders = bookIds.map(() => '?').join(',');
      const [optionalRows] = await db.execute<RowDataPacket[]>(
        `SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN (${OPTIONAL_DEMO_BOOK_TABLES.map(() => '?').join(',')})`,
        [...OPTIONAL_DEMO_BOOK_TABLES],
      );
      const presentOptional = new Set(optionalRows.map((r) => String(r.TABLE_NAME)));
      for (const table of OPTIONAL_DEMO_BOOK_TABLES) {
        if (presentOptional.has(table)) {
          await db.execute(`DELETE FROM ${table} WHERE bookId IN (${bookPlaceholders})`, bookIds);
        }
      }

      await db.execute(`DELETE FROM idempotency_records WHERE bookId IN (${bookPlaceholders})`, bookIds);
      await db.execute(
        `DELETE fad FROM financial_audit_details fad JOIN audit_events ae ON ae.id = fad.eventId WHERE ae.bookId IN (${bookPlaceholders})`,
        bookIds,
      );
      await db.execute(`DELETE FROM audit_events WHERE bookId IN (${bookPlaceholders})`, bookIds);
      await db.execute(`DELETE FROM invitations WHERE bookId IN (${bookPlaceholders})`, bookIds);

      // 先删冲正记录再删普通记录，严格满足 transfer_requests 与 confirmed_transfers 间的外键与 CHECK 约束
      await db.execute(`DELETE FROM confirmed_transfers WHERE bookId IN (${bookPlaceholders}) AND kind = 'REVERSAL'`, bookIds);
      await db.execute(`DELETE FROM transfer_requests WHERE bookId IN (${bookPlaceholders}) AND kind = 'REVERSAL'`, bookIds);
      await db.execute(`DELETE FROM confirmed_transfers WHERE bookId IN (${bookPlaceholders})`, bookIds);
      await db.execute(`DELETE FROM transfer_requests WHERE bookId IN (${bookPlaceholders})`, bookIds);

      await db.execute(`UPDATE expenses SET currentRevision=NULL WHERE bookId IN (${bookPlaceholders})`, bookIds);
      await db.execute(`DELETE FROM expense_shares WHERE bookId IN (${bookPlaceholders})`, bookIds);
      await db.execute(`DELETE FROM expense_versions WHERE bookId IN (${bookPlaceholders})`, bookIds);
      await db.execute(`DELETE FROM expenses WHERE bookId IN (${bookPlaceholders})`, bookIds);

      await db.execute(`DELETE FROM book_members WHERE bookId IN (${bookPlaceholders})`, bookIds);
      const [delBooks] = await db.execute<ResultSetHeader>(`DELETE FROM books WHERE id IN (${bookPlaceholders})`, bookIds);
      report.deletedBooks += Number(delBooks.affectedRows ?? 0);
    }

    // 仅清理已经没有任何保留账本或成员关系的可释放体验用户及其会话/幂等缓存
    const [deletableRows] = await db.execute<RowDataPacket[]>(
      `SELECT id FROM users WHERE id IN (${userPlaceholders}) AND email LIKE ?
       AND NOT EXISTS (SELECT 1 FROM books WHERE createdByUserId = users.id)
       AND NOT EXISTS (SELECT 1 FROM book_members WHERE userId = users.id) FOR UPDATE`,
      [...userIds, emailPattern],
    );
    const deletableUserIds = deletableRows.map((row) => String(row.id));

    if (deletableUserIds.length > 0) {
      const delPlaceholders = deletableUserIds.map(() => '?').join(',');
      await db.execute(`DELETE FROM sessions WHERE userId IN (${delPlaceholders})`, deletableUserIds);
      await db.execute(`DELETE FROM idempotency_records WHERE actorId IN (${delPlaceholders})`, deletableUserIds);
      const [delUsers] = await db.execute<ResultSetHeader>(
        `DELETE FROM users WHERE id IN (${delPlaceholders}) AND email LIKE ?`,
        [...deletableUserIds, emailPattern],
      );
      report.deletedUsers += Number(delUsers.affectedRows ?? 0);
    }
    return userIds.length;
  }

  for (let batch = 0; batch < maxBatches; batch++) {
    if (mode === 'plan') {
      if (await scanBatch() < batchSize) return report;
      continue;
    }
    if (typeof db.beginTransaction !== 'function' || typeof db.commit !== 'function' || typeof db.rollback !== 'function') {
      throw new Error('体验沙盒 apply 需要完整事务方法 beginTransaction、commit、rollback');
    }
    await db.beginTransaction();
    try {
      const scanned = await scanBatch();
      await db.commit();
      if (scanned < batchSize) return report;
    } catch (error) {
      await db.rollback();
      throw error;
    }
  }
  if (cursor) report.nextCursor = cursor;
  return report;
}

export async function mainCleanup(
  args = process.argv.slice(2),
  env: Record<string, string | undefined> = process.env,
  dependencies: { config?: typeof databaseConfig; createConnection?: typeof mysql.createConnection } = {},
): Promise<void> {
  let db: Connection | undefined;
  try {
    const { mode } = parseCleanupArgs(args);
    if (mode === 'apply' && env.HEJI_ALLOW_CLEANUP !== 'yes') {
      console.error('执行数据清理前须取得确认并显式设置 HEJI_ALLOW_CLEANUP=yes。');
      process.exitCode = 1;
      return;
    }
    const config = (dependencies.config ?? databaseConfig)();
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

    db = await (dependencies.createConnection ?? mysql.createConnection)({
      ...config,
      timezone: 'Z',
      multipleStatements: false,
    });
    const report = await runCleanup(db, mode, mode === 'apply' ? { batchPauseMs: 50 } : {});
    const demoReport = await cleanupExpiredDemoSandboxes(db, mode);
    console.log(JSON.stringify({
      ...report,
      demoSandboxes: demoReport,
      databaseConnected: true,
    }, null, 2));
  } catch (error) {
    const code = (error as { code?: unknown }).code;
    console.error(typeof code === 'string' && /^ER_[A-Z0-9_]+$/.test(code)
      ? `清理脚本停止，数据库错误码：${code}`
      : '清理脚本停止，请检查运行模式、权限门禁与数据库配置。');
    process.exitCode = 1;
  } finally {
    await db?.end();
  }
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  await mainCleanup();
}
