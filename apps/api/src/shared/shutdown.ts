import type { IncomingMessage, Server, ServerResponse } from 'node:http';
import type { Logger } from './logger.ts';

export interface ShutdownServer {
  listening?: boolean;
  on(event: 'request', listener: (req: IncomingMessage, res: ServerResponse) => void): unknown;
  close(callback?: (err?: Error) => void): unknown;
  closeIdleConnections?: (() => void) | undefined;
  closeAllConnections?: (() => void) | undefined;
}

export interface GracefulShutdownOptions {
  server: ShutdownServer;
  setDraining: (draining: boolean) => void;
  closeRealtime?: (() => void | Promise<void>) | undefined;
  closePool?: (() => Promise<void>) | undefined;
  logger?: Logger | undefined;
  drainDelayMs?: number | undefined;
  timeoutMs?: number | undefined;
  exit?: ((code: number) => void) | undefined;
}

/**
 * 创建幂等优雅停机控制器：
 * 1) 立即切换 draining（使就绪探针返回 503）
 * 2) 关闭 /ws 实时连接并停止接收新升级
 * 3) 停止接收新 HTTP 连接，释放空闲 keep-alive 并等待在途请求完成
 * 4) 关闭数据库连接池并退出
 */
export function createGracefulShutdown(options: GracefulShutdownOptions): (signal: string) => Promise<void> {
  const {
    server,
    setDraining,
    closeRealtime,
    closePool,
    logger,
    drainDelayMs = 0,
    timeoutMs = 10000,
    exit = (code: number) => process.exit(code),
  } = options;

  let inFlight = 0;
  let draining = false;
  const idleWaiters: Array<() => void> = [];

  const notifyIfIdle = () => {
    if (inFlight !== 0) return;
    if (draining) server.closeIdleConnections?.();
    while (idleWaiters.length > 0) {
      idleWaiters.shift()?.();
    }
  };

  server.on('request', (_req, res) => {
    inFlight++;
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      inFlight = Math.max(0, inFlight - 1);
      notifyIfIdle();
    };
    res.once('finish', finish);
    res.once('close', finish);
  });

  const waitForInFlight = (): Promise<void> => {
    if (inFlight === 0) return Promise.resolve();
    return new Promise<void>((resolve) => {
      idleWaiters.push(resolve);
    });
  };

  let shutdownPromise: Promise<void> | undefined;

  return function shutdown(signal: string): Promise<void> {
    if (shutdownPromise) return shutdownPromise;

    shutdownPromise = (async () => {
      draining = true;
      setDraining(true);
      logger?.info('server.draining', { signal, inFlight });

      let timedOut = false;
      let timer: ReturnType<typeof setTimeout> | undefined;

      try {
        if (drainDelayMs > 0) {
          await new Promise<void>((resolve) => setTimeout(resolve, drainDelayMs));
        }

        // Start teardown timeout only after LB drain window so valid DRAIN_DELAY_MS <= 30s never trips exit(1).
        timer = setTimeout(() => {
          timedOut = true;
          logger?.error('server.shutdown_timeout', { signal, inFlight });
          server.closeAllConnections?.();
          exit(1);
        }, timeoutMs);
        timer.unref?.();

        await closeRealtime?.();
        if (timedOut) return;
        logger?.info('server.realtime_closed', { signal });

        const closeHttpPromise = server.listening === false
          ? Promise.resolve()
          : new Promise<void>((resolve, reject) => {
              server.close((err?: Error) => {
                if (err && (err as NodeJS.ErrnoException).code !== 'ERR_SERVER_NOT_RUNNING') {
                  reject(err);
                  return;
                }
                resolve();
              });
            });

        server.closeIdleConnections?.();
        await waitForInFlight();
        if (timedOut) return;
        server.closeIdleConnections?.();
        await closeHttpPromise;
        if (timedOut) return;
        logger?.info('server.http_closed', { signal });

        await closePool?.();
        if (timedOut) return;
        logger?.info('server.pool_closed', { signal });

        if (timer) clearTimeout(timer);
        exit(0);
      } catch (error) {
        if (timer) clearTimeout(timer);
        if (timedOut) return;
        logger?.error('server.shutdown_failed', { signal, error });
        server.closeAllConnections?.();
        exit(1);
      }
    })();

    return shutdownPromise;
  };
}

export type _EnsureHttpServerCompatibility = Server extends ShutdownServer ? true : never;
