import { createApp } from './app.ts';
import { createServer } from 'node:http';
import { databaseConfig, createDatabasePool } from './shared/database.ts';
import { MysqlFinanceStore } from './modules/finance/mysql-store.ts';
import { attachRealtime } from './modules/realtime/server.ts';
import { createLogger } from './shared/logger.ts';
import { createGracefulShutdown } from './shared/shutdown.ts';

const port = Number(process.env.PORT ?? '3001');
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('PORT须为1至65535的整数');
const origin = process.env.APP_ORIGIN ?? 'http://127.0.0.1:5174';
const secure = process.env.NODE_ENV === 'production';
if (new URL(origin).origin !== origin || (secure && !origin.startsWith('https://'))) {
  throw new Error('APP_ORIGIN配置无效');
}
const drainDelayRaw = process.env.DRAIN_DELAY_MS ?? '0';
const drainDelayMs = Number(drainDelayRaw);
if (!Number.isInteger(drainDelayMs) || drainDelayMs < 0 || drainDelayMs > 30000) {
  throw new Error('DRAIN_DELAY_MS须为0至30000的整数');
}

const logger = createLogger();
let draining = false;

const config = databaseConfig();
const pool = config ? createDatabasePool(config) : undefined;
const store = pool ? new MysqlFinanceStore(pool) : undefined;
const server = createServer(
  createApp(
    store,
    { origin, secureCookies: secure, trustProxy: secure, isDraining: () => draining, logger },
    store,
  ),
);
const closeRealtime = store ? attachRealtime(server, store, { origin, secureCookies: secure }) : undefined;

const shutdown = createGracefulShutdown({
  server,
  setDraining: (value) => {
    draining = value;
  },
  closeRealtime,
  closePool: pool ? () => pool.end() : undefined,
  logger,
  drainDelayMs,
  timeoutMs: 10000,
});

server.once('error', (error: NodeJS.ErrnoException) => {
  logger.error('server.listen_failed', {
    code: error.code ?? 'UNKNOWN',
    message: error.code === 'EADDRINUSE' ? 'API端口已被占用，请设置空闲PORT后重试。' : 'API启动失败，请检查监听配置。',
  });
  process.exitCode = 1;
});

server.listen(port, '127.0.0.1', () => {
  logger.info('server.listening', { host: '127.0.0.1', port });
});

process.once('SIGINT', () => {
  void shutdown('SIGINT');
});
process.once('SIGTERM', () => {
  void shutdown('SIGTERM');
});
