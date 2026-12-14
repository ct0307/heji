import test from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { randomUUID } from 'node:crypto';
import type { Pool, PoolConnection } from 'mysql2/promise';
import { createApp } from '../../apps/api/src/app.ts';
import { createTrustProxyPredicate, parseApiRuntimeConfig } from '../../apps/api/src/shared/runtime-config.ts';
import { MysqlM1Store } from '../../apps/api/src/modules/m1/mysql-store.ts';
import type { M1Store } from '../../apps/api/src/modules/m1/contracts.ts';
import { csrfFor, newToken, tokenHash } from '../../apps/api/src/modules/identity/security.ts';
import { ApiFault } from '../../apps/api/src/shared/errors.ts';

test('运行时配置解析支持 HOST、可信代理跳数/CIDR、配额与注册开关并拒绝非法值', () => {
  const defaults = parseApiRuntimeConfig({});
  assert.equal(defaults.host, '127.0.0.1');
  assert.equal(defaults.port, 3001);
  assert.equal(defaults.trustProxy, false);
  assert.equal(defaults.trustProxyHops, 1);
  assert.deepEqual(defaults.trustedProxyCidrs, ['127.0.0.1/32', '::1/128']);
  assert.equal(defaults.maxActiveBooksPerUser, 20);
  assert.equal(defaults.maxActiveInvitationsPerBook, 5);
  assert.equal(defaults.registrationMode, 'open');

  const prod = parseApiRuntimeConfig({
    NODE_ENV: 'production',
    APP_ORIGIN: 'https://heji.example',
    HOST: '0.0.0.0',
    PORT: '3001',
    TRUST_PROXY_HOPS: '2',
    TRUSTED_PROXY_CIDRS: '127.0.0.1, 172.16.0.0/12, 10.0.0.0/8, fc00::/7',
    MAX_ACTIVE_BOOKS_PER_USER: '30',
    MAX_ACTIVE_INVITATIONS_PER_BOOK: '8',
    REGISTRATION_MODE: 'closed',
  });
  assert.equal(prod.host, '0.0.0.0');
  assert.equal(prod.trustProxy, true);
  assert.equal(prod.trustProxyHops, 2);
  assert.deepEqual(prod.trustedProxyCidrs, ['127.0.0.1', '172.16.0.0/12', '10.0.0.0/8', 'fc00::/7']);
  assert.equal(prod.maxActiveBooksPerUser, 30);
  assert.equal(prod.maxActiveInvitationsPerBook, 8);
  assert.equal(prod.registrationMode, 'closed');

  assert.throws(() => parseApiRuntimeConfig({ HOST: '   ' }));
  assert.throws(() => parseApiRuntimeConfig({ TRUST_PROXY_HOPS: '-1' }));
  assert.throws(() => parseApiRuntimeConfig({ TRUSTED_PROXY_CIDRS: '172.16.0.0/99' }));
  assert.throws(() => parseApiRuntimeConfig({ TRUSTED_PROXY_CIDRS: '192.168.1.0/' }));
  assert.throws(() => parseApiRuntimeConfig({ TRUSTED_PROXY_CIDRS: '2001:db8::/' }));
  assert.throws(() => parseApiRuntimeConfig({ TRUSTED_PROXY_CIDRS: '10.0.0.0/8,' }));
  assert.throws(() => parseApiRuntimeConfig({ MAX_ACTIVE_BOOKS_PER_USER: '0' }));
  assert.throws(() => parseApiRuntimeConfig({ MAX_ACTIVE_INVITATIONS_PER_BOOK: 'abc' }));
  assert.throws(() => parseApiRuntimeConfig({ REGISTRATION_MODE: 'invite-only' }));
});

test('可信代理 CIDR 与跳数校验：伪造 X-Forwarded-For 不可绕过限流', async () => {
  const predicate = createTrustProxyPredicate(1, ['127.0.0.1/32', '172.16.0.0/12', 'fc00::/7', '2001:db8::192.0.2.0/120']);
  assert.equal(predicate('127.0.0.1', 0), true);
  assert.equal(predicate('::ffff:172.18.0.5', 0), true);
  assert.equal(predicate('fd00::10', 0), true);
  assert.equal(predicate('2001:db8::192.0.2.42', 0), true);
  assert.equal(predicate('2001:db8::198.51.100.42', 0), false);
  assert.equal(predicate('172.18.0.5', 1), false);
  assert.equal(predicate('203.0.113.7', 0), false);

  // 两跳模式但第 1 跳并非白名单代理时，必须停在非白名单 IP
  const twoHop = createTrustProxyPredicate(2, ['127.0.0.1/32', '172.16.0.0/12']);
  assert.equal(twoHop('127.0.0.1', 0), true);
  assert.equal(twoHop('172.18.0.2', 1), true);
  assert.equal(twoHop('198.51.100.9', 1), false);
  assert.equal(twoHop('172.18.0.2', 2), false);

  // HTTP 实测：只允许 1 跳白名单代理，客户端伪造左侧 X-Forwarded-For 不影响限流键
  const keys: string[] = [];
  const store = {
    async consumeLimit(key: string) {
      keys.push(key);
      return true;
    },
    async createAnonymousSession() {},
  } as unknown as M1Store;

  const server = createApp(store, {
    origin: 'https://ledger.example',
    secureCookies: true,
    trustProxy: true,
    trustProxyHops: 1,
    trustedProxyCidrs: ['127.0.0.1/32', '172.16.0.0/12'],
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');

  try {
    // 代理把真实客户端 198.51.100.20 追加在最右侧，攻击者伪造的 10.0.0.1 / 203.0.113.99 在左侧
    const res = await fetch(`http://127.0.0.1:${address.port}/api/v1/auth/csrf`, {
      headers: {
        'X-Forwarded-For': '203.0.113.99, 10.0.0.1, 198.51.100.20',
        'X-Forwarded-Proto': 'https',
      },
    });
    assert.equal(res.status, 200);
    assert.equal(keys[0], tokenHash('csrf:198.51.100.20'));

    // 若直连未授权代理白名单（例如仅允许 172.16.0.0/12，不信任 127.0.0.1），则彻底忽略 X-Forwarded-For
    const untrustedKeys: string[] = [];
    const strictServer = createApp(
      {
        async consumeLimit(key: string) {
          untrustedKeys.push(key);
          return true;
        },
        async createAnonymousSession() {},
      } as unknown as M1Store,
      {
        origin: 'https://ledger.example',
        secureCookies: true,
        trustProxy: true,
        trustProxyHops: 1,
        trustedProxyCidrs: ['172.16.0.0/12'],
        logger: false,
      },
    ).listen(0, '127.0.0.1');
    await once(strictServer, 'listening');
    const strictAddr = strictServer.address();
    assert.ok(strictAddr && typeof strictAddr !== 'string');
    try {
      const strictRes = await fetch(`http://127.0.0.1:${strictAddr.port}/api/v1/auth/csrf`, {
        headers: { 'X-Forwarded-For': '203.0.113.99' },
      });
      assert.equal(strictRes.status, 200);
      assert.equal(untrustedKeys[0], tokenHash('csrf:127.0.0.1'));
    } finally {
      strictServer.closeAllConnections();
      await new Promise<void>((resolve) => strictServer.close(() => resolve()));
    }
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

test('MysqlM1Store 配额门禁：单用户活跃账本上限与单账本同时有效邀请上限超限抛 429 QUOTA_EXCEEDED', async () => {
  const userId = randomUUID();
  const bookId = randomUUID();
  const queries: Array<{ sql: string; params: unknown[] | undefined }> = [];
  let activeBookCount = 20;
  let activeInviteCount = 5;

  const conn = {
    async beginTransaction() {},
    async commit() {},
    async rollback() {},
    release() {},
    async execute(sql: string, params?: unknown[]) {
      queries.push({ sql, params });
      if (sql.includes('FROM book_members m JOIN books b')) {
        return [[{ total: activeBookCount }], []];
      }
      if (sql.includes('SELECT * FROM books WHERE id=? FOR UPDATE')) {
        return [[{ id: bookId, name: '家', createdByUserId: userId, isArchived: 0, financialVersion: '0' }], []];
      }
      if (sql.includes("SELECT id FROM book_members WHERE bookId=? AND userId=? AND status='ACTIVE'")) {
        return [[{ id: randomUUID() }], []];
      }
      if (sql.includes('FROM invitations WHERE bookId=?')) {
        return [[{ total: activeInviteCount }], []];
      }
      if (sql.includes('SELECT financialVersion FROM books WHERE id=?')) {
        return [[{ financialVersion: '0' }], []];
      }
      return [[], []];
    },
  } as unknown as PoolConnection;

  const pool = {
    async getConnection() {
      return conn;
    },
    async execute(sql: string, params?: unknown[]) {
      return (conn.execute as (q: string, p?: unknown[]) => Promise<unknown>)(sql, params);
    },
  } as unknown as Pool;

  const store = new MysqlM1Store(pool);

  // 默认配额 20 本活跃账本、5 个有效邀请
  await assert.rejects(
    () => store.createBook(userId, '第21本账'),
    (error: unknown) => error instanceof ApiFault && error.status === 429 && error.code === 'QUOTA_EXCEEDED',
  );
  const bookCountSql = queries.find((q) => q.sql.includes('FROM book_members m JOIN books b'))?.sql ?? '';
  assert.match(bookCountSql, /m\.status='ACTIVE'/);
  assert.match(bookCountSql, /b\.isArchived=FALSE/);

  await assert.rejects(
    () => store.createInvitation(userId, bookId, tokenHash(newToken())),
    (error: unknown) => error instanceof ApiFault && error.status === 429 && error.code === 'QUOTA_EXCEEDED',
  );
  const inviteCountSql = queries.find((q) => q.sql.includes('FROM invitations WHERE bookId=?'))?.sql ?? '';
  assert.match(inviteCountSql, /revokedAt IS NULL/);
  assert.match(inviteCountSql, /consumedAt IS NULL/);
  assert.match(inviteCountSql, /expiresAt>UTC_TIMESTAMP\(3\)/);

  // 未达上限时放行
  activeBookCount = 19;
  const createdBook = await store.createBook(userId, '第20本账');
  assert.equal(createdBook.name, '第20本账');

  activeInviteCount = 4;
  const createdInvite = await store.createInvitation(userId, bookId, tokenHash(newToken()));
  assert.equal(createdInvite.expiresInHours, 24);

  // 自定义覆盖配额也生效，并通过 HTTP 返回 429 QUOTA_EXCEEDED
  const customStore = new MysqlM1Store(pool, { maxActiveBooksPerUser: 2, maxActiveInvitationsPerBook: 1 });
  activeBookCount = 2;
  activeInviteCount = 1;
  const sid = newToken();
  const httpStore = {
    async findSession() {
      return { user: { id: userId, email: 'q@example.com', displayName: '测试' } };
    },
    async createBook(uid: string, name: string) {
      return customStore.createBook(uid, name);
    },
    async createInvitation(uid: string, bid: string, hash: string) {
      return customStore.createInvitation(uid, bid, hash);
    },
  } as unknown as M1Store;

  const server = createApp(httpStore, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  const base = `http://127.0.0.1:${address.port}/api/v1`;

  try {
    const bookRes = await fetch(`${base}/books`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ name: '超限账本' }),
    });
    assert.equal(bookRes.status, 429);
    assert.equal((await bookRes.json()).error.code, 'QUOTA_EXCEEDED');

    const inviteRes = await fetch(`${base}/books/${bookId}/invitations`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: '{}',
    });
    assert.equal(inviteRes.status, 429);
    assert.equal((await inviteRes.json()).error.code, 'QUOTA_EXCEEDED');
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

test('REGISTRATION_MODE=closed 熔断注册但保留已登录 409 与 CSRF/Origin 校验', async () => {
  const sid = newToken();
  let limitCalled = 0;
  let registerCalled = 0;
  let loggedIn = false;

  const store = {
    async findSession() {
      return { user: loggedIn ? { id: randomUUID(), email: 'a@b.com', displayName: 'A' } : null };
    },
    async consumeLimit() {
      limitCalled++;
      return true;
    },
    async register() {
      registerCalled++;
    },
  } as unknown as M1Store;

  const server = createApp(store, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    registrationMode: 'closed',
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  const url = `http://127.0.0.1:${address.port}/api/v1/auth/register`;

  try {
    // 缺 Origin 仍先拒 403 CSRF_INVALID
    const badOrigin = await fetch(url, {
      method: 'POST',
      headers: { Cookie: `heji_sid=${sid}`, 'X-CSRF-Token': csrfFor(sid), 'Content-Type': 'application/json' },
      body: '{}',
    });
    assert.equal(badOrigin.status, 403);
    assert.equal((await badOrigin.json()).error.code, 'CSRF_INVALID');

    // 匿名有效 CSRF 触发熔断 403 REGISTRATION_CLOSED，不消耗限流也不写库
    const closed = await fetch(url, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email: 'new@example.com', password: 'LongPassword123', displayName: '新用户' }),
    });
    assert.equal(closed.status, 403);
    assert.equal((await closed.json()).error.code, 'REGISTRATION_CLOSED');
    assert.equal(limitCalled, 0);
    assert.equal(registerCalled, 0);

    // 已登录仍优先报 409 ALREADY_AUTHENTICATED
    loggedIn = true;
    const already = await fetch(url, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrfFor(sid),
        'Content-Type': 'application/json',
      },
      body: '{}',
    });
    assert.equal(already.status, 409);
    assert.equal((await already.json()).error.code, 'ALREADY_AUTHENTICATED');
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});
