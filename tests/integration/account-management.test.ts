import test from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { randomUUID } from 'node:crypto';
import type { Pool, PoolConnection, ResultSetHeader, RowDataPacket } from 'mysql2/promise';
import { createApp } from '../../apps/api/src/app.ts';
import { MysqlM1Store } from '../../apps/api/src/modules/m1/mysql-store.ts';
import type { M1Store, User, UserWithPassword } from '../../apps/api/src/modules/m1/contracts.ts';
import { hashPassword, verifyPassword } from '../../apps/api/src/modules/identity/password.ts';
import { csrfFor, newToken, tokenHash } from '../../apps/api/src/modules/identity/security.ts';

test('PATCH /api/v1/auth/me 校验身份/CSRF/昵称长度并更新成员同步事件', async () => {
  const sid = newToken();
  const userId = randomUUID();
  const bookId1 = randomUUID();
  const bookId2 = randomUUID();
  let currentUser: User = { id: userId, email: 'user@example.com', displayName: '旧昵称' };

  const store = {
    async findSession() {
      return { user: currentUser };
    },
    async updateDisplayName(uid: string, displayName: string) {
      assert.equal(uid, userId);
      currentUser = { ...currentUser, displayName };
      return currentUser;
    },
  } as unknown as M1Store;

  const server = createApp(store, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const addr = server.address();
  assert.ok(addr && typeof addr !== 'string');
  const url = `http://127.0.0.1:${addr.port}/api/v1/auth/me`;

  try {
    // 缺 Cookie 401
    const noAuth = await fetch(url, {
      method: 'PATCH',
      headers: { Origin: 'http://127.0.0.1:5174', 'Content-Type': 'application/json' },
      body: JSON.stringify({ displayName: '新昵称' }),
    });
    assert.equal(noAuth.status, 401);

    // 空白与超长 422
    for (const badName of ['   ', '甲'.repeat(41)]) {
      const bad = await fetch(url, {
        method: 'PATCH',
        headers: {
          Origin: 'http://127.0.0.1:5174',
          Cookie: `heji_sid=${sid}`,
          'X-CSRF-Token': csrfFor(sid),
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ displayName: badName }),
      });
      assert.equal(bad.status, 422);
      assert.equal((await bad.json()).error.code, 'INVALID_INPUT');
    }

    // 成功改名
    const ok = await fetch(url, {
      method: 'PATCH',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ displayName: '  林小合  ' }),
    });
    assert.equal(ok.status, 200);
    assert.deepEqual((await ok.json()).data, { id: userId, email: 'user@example.com', displayName: '林小合' });
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }

  // MysqlM1Store.updateDisplayName 事务内更新昵称并向所在活跃账本广播 MEMBER 失效事件
  const published: unknown[] = [];
  const conn = {
    async beginTransaction() {},
    async commit() {},
    async rollback() {},
    release() {},
    async execute(sql: string) {
      if (sql.startsWith('SELECT id,email,displayName FROM users')) {
        return [[{ id: userId, email: 'user@example.com', displayName: '林小合' }] as RowDataPacket[], []];
      }
      if (sql.includes("FROM books b JOIN book_members m")) {
        return [
          [
            { id: bookId1, financialVersion: '3' },
            { id: bookId2, financialVersion: '9' },
          ] as RowDataPacket[],
          [],
        ];
      }
      return [{ affectedRows: 1 } as ResultSetHeader, []];
    },
  } as unknown as PoolConnection;
  const pool = { async getConnection() { return conn; } } as unknown as Pool;
  const mysqlStore = new MysqlM1Store(pool);
  mysqlStore.changes.onChange(async (events) => {
    published.push(...events);
  });
  const updated = await mysqlStore.updateDisplayName(userId, '林小合');
  assert.equal(updated.displayName, '林小合');
  assert.equal(published.length, 2);
});

test('POST /api/v1/auth/password 验证原密码、拒绝演示账号、吊销其他全部会话并踢断旧 /ws 与轮换 Cookie', async () => {
  const sid = newToken();
  const otherSidHash = tokenHash(newToken());
  const oldSidHash = tokenHash(sid);
  const userId = randomUUID();
  const oldPass = 'OldStrongPass!2026';
  const newPass = 'NewStrongPass!2026';
  let storedHash = await hashPassword(oldPass);
  let email = 'member@example.com';

  const closedSessionHashes: string[] = [];
  const executedSql: Array<{ sql: string; params: unknown[] | undefined }> = [];

  const conn = {
    async beginTransaction() {},
    async commit() {},
    async rollback() {},
    release() {},
    async execute(sql: string, params?: unknown[]) {
      executedSql.push({ sql, params });
      if (sql.includes('SELECT idHash FROM sessions WHERE idHash=UNHEX(?)')) {
        return [[{ idHash: Buffer.from(oldSidHash, 'hex') }] as RowDataPacket[], []];
      }
      if (sql.includes('SELECT LOWER(HEX(idHash)) AS idHash FROM sessions WHERE userId=?')) {
        return [[{ idHash: oldSidHash }, { idHash: otherSidHash }] as RowDataPacket[], []];
      }
      if (sql.startsWith('UPDATE users SET passwordHash=?')) {
        storedHash = String(params?.[0]);
      }
      return [{ affectedRows: 1 } as ResultSetHeader, []];
    },
  } as unknown as PoolConnection;
  const pool = {
    async getConnection() {
      return conn;
    },
    async execute(sql: string) {
      if (sql.includes('SELECT id,email,displayName,passwordHash FROM users WHERE id=?')) {
        return [[{ id: userId, email, displayName: '成员', passwordHash: storedHash }] as RowDataPacket[], []];
      }
      return [[], []];
    },
  } as unknown as Pool;

  const mysqlStore = new MysqlM1Store(pool);
  mysqlStore.changes.onSessionClosed((hash) => {
    closedSessionHashes.push(hash);
  });

  const store = {
    async findSession() {
      return { user: { id: userId, email, displayName: '成员' } };
    },
    async consumeLimit() {
      return true;
    },
    async findUserById(uid: string): Promise<UserWithPassword | undefined> {
      return mysqlStore.findUserById(uid);
    },
    async changePassword(uid: string, oldHash: string, newHash: string, nextPassHash: string) {
      return mysqlStore.changePassword(uid, oldHash, newHash, nextPassHash);
    },
  } as unknown as M1Store;

  const server = createApp(store, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const addr = server.address();
  assert.ok(addr && typeof addr !== 'string');
  const url = `http://127.0.0.1:${addr.port}/api/v1/auth/password`;

  try {
    // 1. 新密码过短 422
    const weak = await fetch(url, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ currentPassword: oldPass, newPassword: 'short' }),
    });
    assert.equal(weak.status, 422);
    assert.equal((await weak.json()).error.code, 'INVALID_PASSWORD');

    // 2. 原密码错误 403，不轮换 Cookie 也不关闭会话
    const wrong = await fetch(url, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ currentPassword: 'WrongPassword123', newPassword: newPass }),
    });
    assert.equal(wrong.status, 403);
    assert.equal((await wrong.json()).error.code, 'INVALID_CURRENT_PASSWORD');
    assert.equal(closedSessionHashes.length, 0);

    // 3. 修改成功：更新 Argon2id、同事务吊销旧会话并插入新会话、踢断旧端 /ws、轮换 sid Cookie 与 csrfToken
    const ok = await fetch(url, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ currentPassword: oldPass, newPassword: newPass }),
    });
    assert.equal(ok.status, 200);
    const body = (await ok.json()).data;
    assert.equal(typeof body.csrfToken, 'string');
    assert.notEqual(body.csrfToken, csrfFor(sid));
    assert.match(ok.headers.get('set-cookie') ?? '', /heji_sid=/);
    assert.equal(await verifyPassword(storedHash, newPass), true);
    assert.deepEqual(closedSessionHashes.sort(), [oldSidHash, otherSidHash].sort());
    assert.equal(executedSql.some((q) => q.sql.includes('DELETE FROM sessions WHERE userId=?')), true);

    // 4. 演示账号禁止改密
    email = 'demo-123@demo.heji.invalid';
    const demoDenied = await fetch(url, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ currentPassword: newPass, newPassword: 'AnotherStrongPass1' }),
    });
    assert.equal(demoDenied.status, 403);
    assert.equal((await demoDenied.json()).error.code, 'DEMO_ACCOUNT_RESTRICTED');
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});
