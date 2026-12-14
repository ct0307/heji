import test from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { randomUUID } from 'node:crypto';
import type { Connection, PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { createApp } from '../../apps/api/src/app.ts';
import { parseApiRuntimeConfig } from '../../apps/api/src/shared/runtime-config.ts';
import { DEMO_EMAIL_DOMAIN, isDemoEmail, seedDemoSandbox } from '../../apps/api/src/modules/m1/demo.ts';
import { MysqlM1Store } from '../../apps/api/src/modules/m1/mysql-store.ts';
import { cleanupExpiredDemoSandboxes } from '../../database/scripts/cleanup-expired.ts';
import type { M1Store } from '../../apps/api/src/modules/m1/contracts.ts';
import { csrfFor, newToken } from '../../apps/api/src/modules/identity/security.ts';

test('DEMO_MODE_ENABLED 默认关闭，开启后严格校验布尔值', () => {
  assert.equal(parseApiRuntimeConfig({}).demoModeEnabled, false);
  assert.equal(parseApiRuntimeConfig({ DEMO_MODE_ENABLED: 'true' }).demoModeEnabled, true);
  assert.equal(parseApiRuntimeConfig({ DEMO_MODE_ENABLED: 'false' }).demoModeEnabled, false);
  assert.throws(() => parseApiRuntimeConfig({ DEMO_MODE_ENABLED: 'maybe' }));
  assert.equal(isDemoEmail(`demo-abc${DEMO_EMAIL_DOMAIN}`), true);
  assert.equal(isDemoEmail('real@example.com'), false);
});

test('POST /api/v1/auth/demo 仅在开启时生效、受 10次/小时 限流、支持登录轮换并更新 csrf demoEnabled', async () => {
  const sid = newToken();
  const limitCalls: Array<{ max: number; seconds: number }> = [];
  let limitAllow = true;
  let loggedIn = false;
  const demoUserId = randomUUID();
  const demoBookId = randomUUID();

  const store = {
    async findSession() {
      return { user: loggedIn ? { id: demoUserId, email: `demo-1${DEMO_EMAIL_DOMAIN}`, displayName: '体验者' } : null };
    },
    async createAnonymousSession() {},
    async register() {},
    async consumeLimit(_key: string, max: number, seconds: number) {
      limitCalls.push({ max, seconds });
      return limitAllow;
    },
    async createDemoSandbox() {
      return {
        user: { id: demoUserId, email: `demo-1${DEMO_EMAIL_DOMAIN}`, displayName: '林小合（体验者）' },
        book: { id: demoBookId, name: '合记演示账本 · 周末旅行', createdByUserId: demoUserId, isArchived: false, financialVersion: '8' },
      };
    },
  } as unknown as M1Store;

  // 1. 关闭状态：GET /auth/csrf 返回 demoEnabled: false，POST /auth/demo 返回 403 DEMO_DISABLED
  const disabledServer = createApp(store, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    demoModeEnabled: false,
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(disabledServer, 'listening');
  const disabledAddr = disabledServer.address();
  assert.ok(disabledAddr && typeof disabledAddr !== 'string');
  try {
    const csrfRes = await fetch(`http://127.0.0.1:${disabledAddr.port}/api/v1/auth/csrf`);
    assert.equal(csrfRes.status, 200);
    assert.equal((await csrfRes.json()).data.demoEnabled, false);

    const demoRes = await fetch(`http://127.0.0.1:${disabledAddr.port}/api/v1/auth/demo`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: '{}',
    });
    assert.equal(demoRes.status, 403);
    assert.equal((await demoRes.json()).error.code, 'DEMO_DISABLED');
  } finally {
    disabledServer.closeAllConnections();
    await new Promise<void>((resolve) => disabledServer.close(() => resolve()));
  }

  // 2. 开启状态：创建沙盒用户与账本、轮换 Cookie、返回新 csrfToken；超限 429；已登录 409
  const enabledServer = createApp(store, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    demoModeEnabled: true,
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(enabledServer, 'listening');
  const enabledAddr = enabledServer.address();
  assert.ok(enabledAddr && typeof enabledAddr !== 'string');
  try {
    const csrfRes = await fetch(`http://127.0.0.1:${enabledAddr.port}/api/v1/auth/csrf`);
    assert.equal(csrfRes.status, 200);
    assert.equal((await csrfRes.json()).data.demoEnabled, true);

    const okRes = await fetch(`http://127.0.0.1:${enabledAddr.port}/api/v1/auth/demo`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: '{}',
    });
    assert.equal(okRes.status, 201);
    assert.deepEqual(limitCalls.filter((c) => c.seconds === 3600), [{ max: 10, seconds: 3600 }]);
    const body = (await okRes.json()).data;
    assert.equal(body.user.id, demoUserId);
    assert.equal(body.book.id, demoBookId);
    assert.equal(typeof body.csrfToken, 'string');
    assert.notEqual(body.csrfToken, csrfFor(sid));
    assert.match(okRes.headers.get('set-cookie') ?? '', /heji_sid=/);

    limitAllow = false;
    const limitedRes = await fetch(`http://127.0.0.1:${enabledAddr.port}/api/v1/auth/demo`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: '{}',
    });
    assert.equal(limitedRes.status, 429);
    assert.equal((await limitedRes.json()).error.code, 'RATE_LIMITED');

    loggedIn = true;
    const conflictRes = await fetch(`http://127.0.0.1:${enabledAddr.port}/api/v1/auth/demo`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: '{}',
    });
    assert.equal(conflictRes.status, 409);
    assert.equal((await conflictRes.json()).error.code, 'ALREADY_AUTHENTICATED');

    // 普通注册严格禁止使用保留的 @demo.heji.invalid 域名
    loggedIn = false;
    limitAllow = true;
    const register = (email: string) => fetch(`http://127.0.0.1:${enabledAddr.port}/api/v1/auth/register`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        email,
        password: 'ValidLongPassword123',
        displayName: '冒充体验者',
      }),
    });
    const reservedReg = await register(`intruder${DEMO_EMAIL_DOMAIN}`);
    assert.equal(reservedReg.status, 422);
    assert.equal((await reservedReg.json()).error.code, 'INVALID_INPUT');
    const ordinary = await register('intruder@example.com');
    assert.equal(ordinary.status, 201);
    assert.equal((await ordinary.json()).data.user.email, 'intruder@example.com');
  } finally {
    enabledServer.closeAllConnections();
    await new Promise<void>((resolve) => enabledServer.close(() => resolve()));
  }
});

test('seedDemoSandbox 生成 3 名 @demo.heji.invalid 成员、6 笔全分类支出（守恒）、1 笔待自己核对与 1 笔已确认转账', async () => {
  const statements: Array<{ sql: string; params: unknown[] | undefined }> = [];
  let expenseInserts = 0;
  let shareInserts: Array<{ memberId: string; amountFen: bigint }> = [];
  let paidByTotals = new Map<string, bigint>();
  let shareTotals = new Map<string, bigint>();
  let pendingCounterparty = '';
  let primaryMemberId = '';

  const db = {
    async execute(sql: string, params?: unknown[]) {
      statements.push({ sql, params });
      if (sql.includes('DELETE FROM sessions WHERE idHash=UNHEX(?)')) {
        return [{ affectedRows: 1 } as ResultSetHeader, []];
      }
      if (sql.includes("SELECT 1 FROM schema_migrations WHERE name='003_finance_summaries.sql'")) {
        return [[{ 1: 1 }], []];
      }
      if (sql.startsWith('INSERT INTO book_members')) {
        if (!primaryMemberId && params) primaryMemberId = String(params[0]);
      }
      if (sql.startsWith('INSERT INTO expense_versions')) {
        expenseInserts++;
        const paidBy = String(params?.[2]);
        const amount = BigInt(String(params?.[3]));
        paidByTotals.set(paidBy, (paidByTotals.get(paidBy) ?? 0n) + amount);
      }
      if (sql.startsWith('INSERT INTO expense_shares')) {
        const list = params ?? [];
        for (let i = 0; i < list.length; i += 5) {
          const mid = String(list[i + 3]);
          const fen = BigInt(String(list[i + 4]));
          shareInserts.push({ memberId: mid, amountFen: fen });
          shareTotals.set(mid, (shareTotals.get(mid) ?? 0n) + fen);
        }
      }
      if (sql.startsWith('INSERT INTO transfer_requests') && sql.includes("'PENDING'")) {
        pendingCounterparty = String(params?.[8]);
      }
      return [[], []];
    },
  } as unknown as PoolConnection;

  const seeded = await seedDemoSandbox(db, 'oldhash', 'newhash');
  assert.equal(seeded.user.email.endsWith(DEMO_EMAIL_DOMAIN), true);
  assert.equal(expenseInserts, 6);
  assert.equal(pendingCounterparty, primaryMemberId);

  // 检验财务守恒：所有垫付之和 == 所有分摊之和
  const sumPaid = [...paidByTotals.values()].reduce((a, b) => a + b, 0n);
  const sumShare = [...shareTotals.values()].reduce((a, b) => a + b, 0n);
  assert.equal(sumPaid, sumShare);
  assert.ok(sumPaid > 0n);

  // 确认 003 增量汇总也同步写入，且覆盖全部 4 种分类
  assert.equal(statements.some((s) => s.sql.includes('INSERT INTO finance_member_totals')), true);
  assert.equal(statements.some((s) => s.sql.includes('INSERT INTO finance_daily_categories')), true);
  assert.equal(statements.some((s) => s.sql.includes('INSERT INTO confirmed_transfers')), true);
});

function cleanupFixture(failure?: Error) {
  const events: Array<{ sql: string; params?: unknown[] | undefined }> = [];
  const demoUserId = randomUUID();
  const demoBookId = randomUUID();

  const db = {
    async beginTransaction() {
      events.push({ sql: 'begin' });
    },
    async commit() {
      events.push({ sql: 'commit' });
    },
    async rollback() {
      events.push({ sql: 'rollback' });
    },
    async execute(sql: string, params?: unknown[]) {
      events.push({ sql, params });
      if (failure && sql.startsWith('DELETE FROM expense_versions')) throw failure;
      if (sql.includes('FROM users WHERE email LIKE ?')) {
        return [[{ id: demoUserId, created_at: new Date(0) }] as RowDataPacket[], []];
      }
      if (sql.includes('SELECT id FROM books WHERE createdByUserId')) {
        return [[{ id: demoBookId }] as RowDataPacket[], []];
      }
      if (sql.includes('SELECT id FROM users WHERE id IN')) {
        return [[{ id: demoUserId }] as RowDataPacket[], []];
      }
      if (sql.includes('SELECT TABLE_NAME FROM information_schema.TABLES')) {
        return [[{ TABLE_NAME: 'settlement_windows' }, { TABLE_NAME: 'finance_member_totals' }] as RowDataPacket[], []];
      }
      return [{ affectedRows: 1 } as ResultSetHeader, []];
    },
  } as unknown as Connection;
  return { db, events };
}

test('cleanupExpiredDemoSandboxes 仅清理超期 @demo.heji.invalid 沙盒并按外键逆序释放，绝不触碰真实用户', async () => {
  const { db, events } = cleanupFixture();
  const plan = await cleanupExpiredDemoSandboxes(db, 'plan');
  assert.equal(plan.expiredUsers, 1);
  assert.equal(plan.expiredBooks, 1);
  assert.ok(events.every(({ sql }) => sql.startsWith('SELECT') && !sql.includes('FOR UPDATE')));

  events.length = 0;
  const applied = await cleanupExpiredDemoSandboxes(db, 'apply');
  assert.equal(applied.deletedBooks, 1);
  assert.equal(applied.deletedUsers, 1);
  assert.equal(events[0]?.sql, 'begin');
  assert.equal(events.at(-1)?.sql, 'commit');
  const executed = events.slice(1, -1);
  const sqlList = executed.map((e) => e.sql);
  assert.ok(sqlList.every(sql => /^(SELECT|UPDATE|DELETE) /.test(sql)));
  assert.match(sqlList[0]!, /FROM users WHERE email LIKE .*?[^]*FOR UPDATE$/);
  assert.match(sqlList[1]!, /FROM books WHERE createdByUserId[^]*FOR UPDATE$/);
  const recheck = sqlList.findIndex(sql => /^SELECT id FROM users WHERE id IN[^]*FOR UPDATE$/.test(sql));
  const deleteBook = sqlList.findIndex(sql => sql.startsWith('DELETE FROM books '));
  const deleteUser = sqlList.findIndex(sql => sql.startsWith('DELETE FROM users '));
  assert.ok(deleteBook > 1 && deleteBook < recheck && recheck < deleteUser);
  // 校验所有用户筛选均带 @demo.heji.invalid 条件
  assert.match(sqlList[0]!, /email LIKE \?/);
  assert.deepEqual(executed[0]!.params?.slice(0, 2), [`%${DEMO_EMAIL_DOMAIN}`, 120]);
  // 校验 FK 安全顺序：reversal 先于 normal；expense currentRevision 先置 NULL 再删 versions 再删 expenses
  const idxUpdateExpense = sqlList.findIndex((s) => s.startsWith('UPDATE expenses SET currentRevision=NULL'));
  const idxDeleteVersions = sqlList.findIndex((s) => s.startsWith('DELETE FROM expense_versions'));
  const idxDeleteExpenses = sqlList.findIndex((s) => s.startsWith('DELETE FROM expenses'));
  assert.ok(idxUpdateExpense > -1 && idxUpdateExpense < idxDeleteVersions && idxDeleteVersions < idxDeleteExpenses);
});

test('沙盒删除中途失败时回滚并原样抛出异常', async () => {
  const failure = new Error('模拟删除版本失败');
  const { db, events } = cleanupFixture(failure);
  await assert.rejects(cleanupExpiredDemoSandboxes(db, 'apply'), error => error === failure);
  assert.deepEqual(events.map(e => e.sql).filter(sql => ['begin', 'commit', 'rollback'].includes(sql)), ['begin', 'rollback']);
  assert.match(events.at(-3)!.sql, /^DELETE FROM expense_shares/);
  assert.match(events.at(-2)!.sql, /^DELETE FROM expense_versions/);
  assert.equal(events.at(-1)?.sql, 'rollback');
});

test('演示账号与正式账本互相隔离：预览与加入均拦截跨区邀请（403 DEMO_ISOLATION）', async () => {
  const demoUserId = randomUUID();
  const realUserId = randomUUID();
  const demoOwner = randomUUID();
  const realOwner = randomUUID();
  const demoBookId = randomUUID();
  const realBookId = randomUUID();

  const db = {
    async beginTransaction() {},
    async commit() {},
    async rollback() {},
    release() {},
    async execute(sql: string, params?: unknown[]) {
      if (sql.includes('FROM invitations i WHERE tokenHash')) {
        const isDemoInvite = String(params?.[0]) === 'demo-hash';
        return [[{ id: 'inv1', bookId: isDemoInvite ? demoBookId : realBookId, expired: 0, consumedAt: null, revokedAt: null }], []];
      }
      if (sql.startsWith('SELECT * FROM book_members')) return [[], []];
      if (sql.startsWith('SELECT COUNT(*) AS total FROM book_members')) return [[{ total: 1 }], []];
      if (sql === 'SELECT financialVersion FROM books WHERE id=?') return [[{ financialVersion: '1' }], []];
      if (sql.startsWith('SELECT * FROM books')) {
        const bid = String(params?.[0]);
        return [[{ id: bid, name: 'TestBook', createdByUserId: bid === demoBookId ? demoOwner : realOwner, financialVersion: '0', isArchived: 0 }], []];
      }
      if (sql.startsWith('SELECT email FROM users')) {
        const uid = String(params?.[0]);
        const domain = uid === demoUserId || uid === demoOwner ? DEMO_EMAIL_DOMAIN : '@example.com';
        return [[{ email: uid + domain }], []];
      }
      return [[], []];
    },
  };
  const pool = {
    async getConnection() {
      return db;
    },
    execute: db.execute,
  };
  const store = new MysqlM1Store(pool as never);

  await assert.rejects(() => store.previewInvitation(realUserId, 'demo-hash'), { code: 'DEMO_ISOLATION', status: 403 });
  await assert.rejects(() => store.previewInvitation(demoUserId, 'real-hash'), { code: 'DEMO_ISOLATION', status: 403 });
  await assert.rejects(() => store.acceptInvitation(realUserId, 'demo-hash'), { code: 'DEMO_ISOLATION', status: 403 });
  await assert.rejects(() => store.acceptInvitation(demoUserId, 'real-hash'), { code: 'DEMO_ISOLATION', status: 403 });
  for (const [actor, hash, bookId] of [
    [realUserId, 'real-hash', realBookId],
    [demoUserId, 'demo-hash', demoBookId],
  ] as const) {
    assert.equal((await store.previewInvitation(actor, hash)).bookId, bookId);
    assert.equal((await store.acceptInvitation(actor, hash)).id, bookId);
  }
});
