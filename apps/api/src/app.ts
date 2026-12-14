import express from 'express';
import { randomUUID } from 'node:crypto';
import type { M1Store } from './modules/m1/contracts.ts';
import { createM1Router, type M1Options } from './modules/m1/routes.ts';
import { ApiFault } from './shared/errors.ts';
import type { FinanceStore } from './modules/finance/contracts.ts';
import { createLogger, type Logger } from './shared/logger.ts';
import { createTrustProxyPredicate } from './shared/runtime-config.ts';

export interface AppOptions extends M1Options {
  trustProxyHops?: number | undefined;
  trustedProxyCidrs?: readonly string[] | undefined;
  isDraining?: (() => boolean) | undefined;
  logger?: Logger | false | undefined;
}

/** 这里只提供服务基础设施；未实现的业务路由明确返回 JSON 404。 */
export function createApp(
  store?: M1Store,
  options: AppOptions = { origin: 'http://127.0.0.1:5174', secureCookies: false },
  finance?: FinanceStore,
) {
  const app = express();
  const isDraining = options.isDraining ?? (() => false);
  const logger = options.logger === false ? undefined : (options.logger ?? createLogger());

  app.disable('x-powered-by');
  app.set(
    'trust proxy',
    options.trustProxy
      ? createTrustProxyPredicate(options.trustProxyHops ?? 1, options.trustedProxyCidrs)
      : false,
  );

  app.use((req, res, next) => {
    const startNs = process.hrtime.bigint();
    const requestId = randomUUID();
    res.locals.requestId = requestId;
    res.setHeader('X-Request-Id', requestId);
    res.setHeader('X-Content-Type-Options', 'nosniff');
    if (isDraining()) {
      res.setHeader('Connection', 'close');
    }

    let logged = false;
    const emitLog = (aborted: boolean) => {
      if (logged) return;
      logged = true;
      if (!logger) return;
      const durationMs = Number((Number(process.hrtime.bigint() - startNs) / 1_000_000).toFixed(2));
      const status = res.statusCode;
      const errorCode = typeof res.locals.errorCode === 'string'
        ? res.locals.errorCode
        : (aborted && !res.writableEnded ? 'CLIENT_ABORTED' : null);
      const level = status >= 500 ? 'error' : (status >= 400 || aborted ? 'warn' : 'info');
      const prefix = req.baseUrl || (typeof res.locals.routePrefix === 'string' ? res.locals.routePrefix : '');
      const routePath = req.route?.path
        ? (typeof req.route.path === 'string' ? req.route.path : String(req.route.path))
        : undefined;
      const route = routePath ? `${prefix}${routePath}` : 'UNMATCHED';

      logger.logRequest({
        level,
        requestId,
        method: req.method,
        route,
        status,
        durationMs,
        errorCode,
      });
    };

    res.once('finish', () => emitLog(false));
    res.once('close', () => {
      if (!res.writableFinished) emitLog(true);
    });
    next();
  });

  app.use(express.json({ limit: '32kb', type: ['application/json', 'application/merge-patch+json'] }));

  const sendLive = (_req: express.Request, res: express.Response) => {
    res.json({ data: { status: 'ok' } });
  };
  const sendReady = async (_req: express.Request, res: express.Response) => {
    if (isDraining()) {
      res.locals.errorCode = 'SERVICE_UNAVAILABLE';
      res.status(503).json({
        error: {
          code: 'SERVICE_UNAVAILABLE',
          message: '服务正在停机摘流，请稍后重试',
          requestId: res.locals.requestId,
        },
      });
      return;
    }
    try {
      if (!store) throw new Error('STORE_UNAVAILABLE');
      await store.ready();
      if (isDraining()) {
        res.locals.errorCode = 'SERVICE_UNAVAILABLE';
        res.status(503).json({
          error: {
            code: 'SERVICE_UNAVAILABLE',
            message: '服务正在停机摘流，请稍后重试',
            requestId: res.locals.requestId,
          },
        });
        return;
      }
      res.json({ data: { status: 'ready' } });
    } catch {
      res.locals.errorCode = 'SERVICE_UNAVAILABLE';
      res.status(503).json({
        error: {
          code: 'SERVICE_UNAVAILABLE',
          message: '服务暂时不可用，请稍后重试',
          requestId: res.locals.requestId,
        },
      });
    }
  };

  app.get('/healthz', sendLive);
  app.get('/api/v1/health/live', sendLive);
  app.get('/readyz', sendReady);
  app.get('/api/v1/health/ready', sendReady);

  app.use(
    '/api/v1',
    (_req, res, next) => {
      res.locals.routePrefix = '/api/v1';
      next();
    },
    createM1Router(store, options, finance),
  );

  app.use((_req, res) => {
    res.locals.errorCode = 'NOT_FOUND';
    res.status(404).json({
      error: {
        code: 'NOT_FOUND',
        message: '接口不存在',
        requestId: res.locals.requestId,
      },
    });
  });

  app.use((error: unknown, _req: express.Request, res: express.Response, _next: express.NextFunction) => {
    if (error instanceof ApiFault) {
      res.locals.errorCode = error.code;
      if (error.status === 429 && error.code === 'RATE_LIMITED') res.setHeader('Retry-After', '900');
      if (error.code === 'TRANSACTION_RETRY_REQUIRED') res.setHeader('Retry-After', '1');
      res.status(error.status).json({
        error: {
          code: error.code,
          message: error.message,
          requestId: res.locals.requestId,
        },
      });
      return;
    }
    const status = typeof error === 'object' && error !== null && 'status' in error && typeof error.status === 'number'
      ? error.status
      : 500;
    const known = status === 400 || status === 413 || status === 415;
    const code = known ? 'INVALID_REQUEST' : 'INTERNAL_ERROR';
    res.locals.errorCode = code;
    res.status(known ? status : 500).json({
      error: {
        code,
        message: known ? '请求正文或格式无效' : '服务暂时不可用',
        requestId: res.locals.requestId,
      },
    });
  });

  return app;
}
