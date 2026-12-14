import test from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { once } from 'node:events';
import { randomUUID } from 'node:crypto';
import { createApp } from '../../apps/api/src/app.ts';
import { createLogger } from '../../apps/api/src/shared/logger.ts';
import { createGracefulShutdown } from '../../apps/api/src/shared/shutdown.ts';
import type { M1Store } from '../../apps/api/src/modules/m1/contracts.ts';
import { csrfFor, newToken } from '../../apps/api/src/modules/identity/security.ts';

function deferred<T = void>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

test('/healthz 与 /readyz 探针别名及 draining 摘流返回 503', async () => {
  let draining = false;
  let readyCalls = 0;
  const store = {
    async ready() {
      readyCalls++;
    },
  } as unknown as M1Store;

  const server = createApp(
    store,
    { origin: 'http://127.0.0.1:5174', secureCookies: false, isDraining: () => draining, logger: false },
  ).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  const base = `http://127.0.0.1:${address.port}`;

  try {
    const live = await fetch(`${base}/healthz`);
    assert.equal(live.status, 200);
    assert.deepEqual(await live.json(), { data: { status: 'ok' } });
    assert.match(live.headers.get('x-request-id') ?? '', /^[\da-f-]{36}$/);
    assert.equal(live.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(live.headers.get('x-powered-by'), null);

    const ready = await fetch(`${base}/readyz`);
    assert.equal(ready.status, 200);
    assert.deepEqual(await ready.json(), { data: { status: 'ready' } });
    assert.equal(readyCalls, 1);

    // 切换到 draining：存活仍为 200，但 /readyz 与 /api/v1/health/ready 立即返回 503 且不再查询数据库
    draining = true;
    const liveWhileDraining = await fetch(`${base}/healthz`);
    assert.equal(liveWhileDraining.status, 200);

    for (const path of ['/readyz', '/api/v1/health/ready']) {
      const res = await fetch(`${base}${path}`);
      assert.equal(res.status, 503);
      const body = await res.json();
      assert.equal(body.error.code, 'SERVICE_UNAVAILABLE');
      assert.equal(body.error.requestId, res.headers.get('x-request-id'));
      assert.equal('stack' in body.error, false);
    }
    assert.equal(readyCalls, 1);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve, reject) => server.close((err) => (err ? reject(err) : resolve())));
  }
});

test('结构化 JSON 日志包含规定字段且严格脱敏敏感信息', async () => {
  const lines: string[] = [];
  const logger = createLogger({ write: (line) => lines.push(line) });

  const sid = newToken();
  const csrf = csrfFor(sid);
  const inviteToken = newToken();
  const secretPassword = 'VerySecretUserPass!2026';
  const dbDsn = 'mysql://heji_prod_user:TopSecretDbPwd99@10.0.2.15:3306/heji_prod';
  const actorId = randomUUID();
  const bookId = randomUUID();

  const store = {
    async ready() {},
    async findSession() {
      return { user: { id: actorId, email: 'test@example.com', displayName: '测试' } };
    },
    async getBook() {
      return { id: bookId, name: '家庭账本', createdByUserId: actorId, isArchived: false, financialVersion: '1' };
    },
    async findUser() {
      return undefined;
    },
    async consumeLimit() {
      return true;
    },
  } as unknown as M1Store;

  const server = createApp(
    store,
    { origin: 'http://127.0.0.1:5174', secureCookies: false, logger },
  ).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  const base = `http://127.0.0.1:${address.port}`;

  try {
    // 1. 正常 200 路由（含路径参数）
    const okRes = await fetch(`${base}/api/v1/books/${bookId}`, {
      headers: { Cookie: `heji_sid=${sid}` },
    });
    assert.equal(okRes.status, 200);
    const okReqId = okRes.headers.get('x-request-id');

    // 2. 子路由内抛出 ApiFault（401/403/404）仍保留完整模板路由与 errorCode
    const loginRes = await fetch(`${base}/api/v1/auth/login`, {
      method: 'POST',
      headers: {
        Origin: 'http://127.0.0.1:5174',
        Cookie: `heji_sid=${sid}`,
        'X-CSRF-Token': csrf,
        Authorization: `Bearer ${sid}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ email: 'user@example.com', password: secretPassword }),
    });
    assert.equal(loginRes.status, 409);

    // 3. 含敏感 token 的未知路径与查询参数（404）
    const missingRes = await fetch(`${base}/join/${inviteToken}?token=${inviteToken}`, {
      headers: { Cookie: `__Host-heji_sid=${sid}`, 'X-CSRF-Token': csrf },
    });
    assert.equal(missingRes.status, 404);

    // 4. 500 内部错误：route 模板保留，且不泄露 DB 连接串或 stack
    const failStoreServer = createApp(
      {
        async ready() {},
        async findSession() {
          throw new Error(`connect failed ${dbDsn} password=${secretPassword}`);
        },
      } as unknown as M1Store,
      { origin: 'http://127.0.0.1:5174', secureCookies: false, logger },
    ).listen(0, '127.0.0.1');
    await once(failStoreServer, 'listening');
    const failAddr = failStoreServer.address();
    assert.ok(failAddr && typeof failAddr !== 'string');
    try {
      const errRes = await fetch(`http://127.0.0.1:${failAddr.port}/api/v1/books/${bookId}`, {
        headers: { Cookie: `heji_sid=${sid}` },
      });
      assert.equal(errRes.status, 500);
    } finally {
      failStoreServer.closeAllConnections();
      await new Promise<void>((resolve, reject) => failStoreServer.close((err) => (err ? reject(err) : resolve())));
    }

    // 5. 400 JSON 格式错误与 413 过大正文不泄露密码/token，errorCode 为 INVALID_REQUEST
    const badJsonRes = await fetch(`${base}/api/v1/auth/login`, {
      method: 'POST',
      headers: { Origin: 'http://127.0.0.1:5174', 'Content-Type': 'application/json' },
      body: `{"password":"${secretPassword}"`,
    });
    assert.equal(badJsonRes.status, 400);

    // 6. 显式调用 logger.error 传入敏感字段与 Error（不含 stack，包含 postgres DSN 与 argon2id 哈希）
    const fakeError = new Error(`connect ECONNREFUSED ${dbDsn} postgres://u:p@db:5432/app cookie=heji_sid=${sid} /join#${inviteToken}`);
    fakeError.stack = `Error: boom ${secretPassword}\n    at secretFile.ts:1:1`;
    logger.error('db.connect_error', {
      cookie: `heji_sid=${sid}`,
      'x-csrf-token': csrf,
      password: secretPassword,
      passwordHash: '$argon2id$v=19$m=19456,t=2,p=1$salt$hashvalue',
      token: inviteToken,
      dsn: dbDsn,
      error: fakeError,
    });

    assert.ok(lines.length >= 6);
    const parsed = lines.map((line) => JSON.parse(line) as Record<string, unknown>);

    const okLog = parsed[0]!;
    assert.match(String(okLog.ts), /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/);
    assert.equal(okLog.level, 'info');
    assert.equal(okLog.requestId, okReqId);
    assert.equal(okLog.method, 'GET');
    assert.equal(okLog.route, '/api/v1/books/:bookId');
    assert.equal(okLog.status, 200);
    assert.equal(typeof okLog.durationMs, 'number');
    assert.ok((okLog.durationMs as number) >= 0);
    assert.equal(okLog.errorCode, null);

    const conflictLog = parsed[1]!;
    assert.equal(conflictLog.level, 'warn');
    assert.equal(conflictLog.route, '/api/v1/auth/login');
    assert.equal(conflictLog.status, 409);
    assert.equal(conflictLog.errorCode, 'ALREADY_AUTHENTICATED');

    const notFoundLog = parsed[2]!;
    assert.equal(notFoundLog.level, 'warn');
    assert.equal(notFoundLog.route, 'UNMATCHED');
    assert.equal(notFoundLog.status, 404);
    assert.equal(notFoundLog.errorCode, 'NOT_FOUND');

    const errorHttpLog = parsed[3]!;
    assert.equal(errorHttpLog.level, 'error');
    assert.equal(errorHttpLog.route, '/api/v1/books/:bookId');
    assert.equal(errorHttpLog.status, 500);
    assert.equal(errorHttpLog.errorCode, 'INTERNAL_ERROR');

    const badJsonLog = parsed[4]!;
    assert.equal(badJsonLog.level, 'warn');
    assert.equal(badJsonLog.route, 'UNMATCHED');
    assert.equal(badJsonLog.status, 400);
    assert.equal(badJsonLog.errorCode, 'INVALID_REQUEST');

    logger.info('safe.event', { ts: '1970-01-01T00:00:00.000Z', level: 'error', event: 'hijack', note: 'kept' });
    const reservedCheck = JSON.parse(lines.at(-1)!) as Record<string, unknown>;
    assert.equal(reservedCheck.level, 'info');
    assert.equal(reservedCheck.event, 'safe.event');
    assert.notEqual(reservedCheck.ts, '1970-01-01T00:00:00.000Z');
    assert.equal(reservedCheck.note, 'kept');

    // 强校验：任何日志行都不允许出现敏感原文
    const allLogsRaw = lines.join('\n');
    for (const secret of [sid, csrf, inviteToken, secretPassword, 'TopSecretDbPwd99', 'heji_prod_user', 'mysql://', 'postgres://', '$argon2id$', 'secretFile.ts']) {
      assert.equal(allLogsRaw.includes(secret), false, `日志意外泄露敏感信息: ${secret}`);
    }
    const manualErrLog = parsed[5]!;
    assert.equal(manualErrLog.cookie, '[REDACTED]');
    assert.equal(manualErrLog['x-csrf-token'], '[REDACTED]');
    assert.equal(manualErrLog.password, '[REDACTED]');
    assert.equal(manualErrLog.passwordHash, '[REDACTED]');
    assert.equal(manualErrLog.token, '[REDACTED]');
    assert.equal(manualErrLog.dsn, '[REDACTED]');
    assert.equal('stack' in (manualErrLog.error as Record<string, unknown>), false);
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve, reject) => server.close((err) => (err ? reject(err) : resolve())));
  }
});

test('SIGTERM 优雅停机顺序：先切 draining → 关闭 /ws → 等待在途请求完成 → 关闭连接池', async () => {
  const events: string[] = [];
  let draining = false;
  const inFlightStarted = deferred<void>();
  const allowInFlightFinish = deferred<void>();
  const lines: string[] = [];
  const logger = createLogger({ write: (line) => lines.push(line) });

  const store = {
    async findSession() {
      events.push('inFlightStoreReadyStart');
      inFlightStarted.resolve();
      await allowInFlightFinish.promise;
      events.push('inFlightStoreReadyEnd');
      return { user: { id: randomUUID(), email: 'a@b.com', displayName: 'A' } };
    },
  } as unknown as M1Store;

  const app = createApp(
    store,
    { origin: 'http://127.0.0.1:5174', secureCookies: false, isDraining: () => draining, logger },
  );
  const server = createServer(app);
  const shutdown = createGracefulShutdown({
    server,
    setDraining: (value) => {
      draining = value;
      if (value) events.push('draining');
    },
    closeRealtime: async () => {
      events.push('closeWs');
    },
    closePool: async () => {
      events.push('closePool');
    },
    logger,
    timeoutMs: 5000,
    exit: (code) => {
      events.push(`exit:${code}`);
    },
  });

  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  const base = `http://127.0.0.1:${address.port}`;

  // 发起一个慢在途业务请求（非 /readyz 探针），使用合法格式随机 SID
  const sid = newToken();
  const inFlightResponsePromise = fetch(`${base}/api/v1/auth/me`, {
    headers: { Cookie: `heji_sid=${sid}` },
  });
  await inFlightStarted.promise;

  // 触发 SIGTERM 停机，并验证幂等重复调用返回同一 Promise
  const shutdownPromise = shutdown('SIGTERM');
  assert.equal(shutdown('SIGINT'), shutdownPromise);

  // 让事件循环推进，确认已经切到 draining 并关闭 /ws，但在途请求未完前绝不关闭连接池
  await new Promise((resolve) => setTimeout(resolve, 40));
  assert.equal(draining, true);
  assert.deepEqual(events.slice(0, 3), ['inFlightStoreReadyStart', 'draining', 'closeWs']);
  assert.equal(events.includes('closePool'), false);
  assert.equal(events.includes('exit:0'), false);

  // 放行在途请求，确认其正常完成
  allowInFlightFinish.resolve();
  const inFlightResponse = await inFlightResponsePromise;
  assert.equal(inFlightResponse.status, 200);
  await shutdownPromise;

  assert.deepEqual(events, [
    'inFlightStoreReadyStart',
    'draining',
    'closeWs',
    'inFlightStoreReadyEnd',
    'closePool',
    'exit:0',
  ]);
});

test('停机宽限期 draining 期间探针立返 503 且超时强制退出 1', async () => {
  let draining = false;
  const hungRequestStarted = deferred<void>();
  const store = {
    async ready() {
      hungRequestStarted.resolve();
      await new Promise(() => {});
    },
  } as unknown as M1Store;

  const app = createApp(
    store,
    { origin: 'http://127.0.0.1:5174', secureCookies: false, isDraining: () => draining, logger: false },
  );
  const server = createServer(app);
  const exitCodes: number[] = [];
  let poolClosed = false;
  const shutdown = createGracefulShutdown({
    server,
    setDraining: (value) => {
      draining = value;
    },
    closePool: async () => {
      poolClosed = true;
    },
    drainDelayMs: 60,
    timeoutMs: 120,
    exit: (code) => {
      exitCodes.push(code);
    },
  });

  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  const base = `http://127.0.0.1:${address.port}`;

  // 发起一个永不结束的挂起请求
  const hungPromise = fetch(`${base}/readyz`).catch(() => null);
  await hungRequestStarted.promise;

  void shutdown('SIGTERM');
  // 宽限期内探针仍可达并立即返回 503，Connection: close
  await new Promise((resolve) => setTimeout(resolve, 15));
  const probeDuringDrain = await fetch(`${base}/readyz`);
  assert.equal(probeDuringDrain.status, 503);
  assert.equal(probeDuringDrain.headers.get('connection'), 'close');

  // 超时后触发强退 exit(1) 与 closeAllConnections
  await new Promise((resolve) => setTimeout(resolve, 230));
  await hungPromise;
  assert.deepEqual(exitCodes, [1]);
  assert.equal(poolClosed, false);
});

test('drainDelayMs 大于 timeoutMs 时先完成摘流等待再进入关闭超时计时并正常退出 0', async () => {
  let draining = false;
  const server = createServer(createApp(undefined, { origin: 'http://127.0.0.1:5174', secureCookies: false, isDraining: () => draining, logger: false }));
  const exitCodes: number[] = [];
  let poolClosed = false;
  const shutdown = createGracefulShutdown({
    server,
    setDraining: (v) => {
      draining = v;
    },
    closePool: async () => {
      poolClosed = true;
    },
    drainDelayMs: 60,
    timeoutMs: 25,
    exit: (code) => {
      exitCodes.push(code);
    },
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  await shutdown('SIGTERM');
  assert.equal(draining, true);
  assert.equal(poolClosed, true);
  assert.deepEqual(exitCodes, [0]);
});

test('readyz 在 store.ready() 等待期间若进入 draining 仍返回 503', async () => {
  let draining = false;
  const store = {
    async ready() {
      draining = true;
    },
  } as unknown as M1Store;
  const server = createApp(store, {
    origin: 'http://127.0.0.1:5174',
    secureCookies: false,
    isDraining: () => draining,
    logger: false,
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const address = server.address();
  assert.ok(address && typeof address !== 'string');
  try {
    const res = await fetch(`http://127.0.0.1:${address.port}/readyz`);
    assert.equal(res.status, 503);
    assert.equal((await res.json()).error.code, 'SERVICE_UNAVAILABLE');
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve, reject) => server.close((err) => (err ? reject(err) : resolve())));
  }
});
