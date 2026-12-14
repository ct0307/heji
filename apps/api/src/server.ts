import { createApp } from './app.ts';
import { createServer } from 'node:http';
import { databaseConfig, createDatabasePool } from './shared/database.ts';
import { MysqlFinanceStore } from './modules/finance/mysql-store.ts';
import { attachRealtime } from './modules/realtime/server.ts';
import { createLogger } from './shared/logger.ts';
import { createGracefulShutdown } from './shared/shutdown.ts';
import { parseApiRuntimeConfig } from './shared/runtime-config.ts';

const runtime = parseApiRuntimeConfig(process.env);
const logger = createLogger();
let draining = false;

const config = databaseConfig();
const pool = config ? createDatabasePool(config) : undefined;
const store = pool
  ? new MysqlFinanceStore(pool, {
      maxActiveBooksPerUser: runtime.maxActiveBooksPerUser,
      maxActiveInvitationsPerBook: runtime.maxActiveInvitationsPerBook,
    })
  : undefined;

const server = createServer(
  createApp(
    store,
    {
      origin: runtime.origin,
      secureCookies: runtime.secureCookies,
      trustProxy: runtime.trustProxy,
      trustProxyHops: runtime.trustProxyHops,
      trustedProxyCidrs: runtime.trustedProxyCidrs,
      registrationMode: runtime.registrationMode,
      demoModeEnabled: runtime.demoModeEnabled,
      isDraining: () => draining,
      logger,
    },
    store,
  ),
);
const closeRealtime = store
  ? attachRealtime(server, store, { origin: runtime.origin, secureCookies: runtime.secureCookies })
  : undefined;

const shutdown = createGracefulShutdown({
  server,
  setDraining: (value) => {
    draining = value;
  },
  closeRealtime,
  closePool: pool ? () => pool.end() : undefined,
  logger,
  drainDelayMs: runtime.drainDelayMs,
  timeoutMs: 10000,
});

server.once('error', (error: NodeJS.ErrnoException) => {
  logger.error('server.listen_failed', {
    code: error.code ?? 'UNKNOWN',
    message: error.code === 'EADDRINUSE' ? 'API端口已被占用，请设置空闲PORT后重试。' : 'API启动失败，请检查监听配置。',
  });
  process.exitCode = 1;
});

server.listen(runtime.port, runtime.host, () => {
  logger.info('server.listening', { host: runtime.host, port: runtime.port });
});

process.once('SIGINT', () => {
  void shutdown('SIGINT');
});
process.once('SIGTERM', () => {
  void shutdown('SIGTERM');
});
