export type LogLevel = 'info' | 'warn' | 'error';

export interface HttpLogEntry {
  level: LogLevel;
  requestId: string;
  method: string;
  route: string;
  status: number;
  durationMs: number;
  errorCode: string | null;
}

export interface LoggerOptions {
  write?: ((line: string) => void) | undefined;
}

export interface Logger {
  info(event: string, fields?: Record<string, unknown>): void;
  warn(event: string, fields?: Record<string, unknown>): void;
  error(event: string, fields?: Record<string, unknown>): void;
  logRequest(entry: HttpLogEntry): void;
}

const SENSITIVE_KEYS = new Set([
  'cookie',
  'setcookie',
  'xcsrftoken',
  'csrftoken',
  'csrf',
  'authorization',
  'proxyauthorization',
  'password',
  'passwordhash',
  'passwd',
  'pwd',
  'secret',
  'token',
  'invitetoken',
  'invitationtoken',
  'sid',
  'session',
  'sessionid',
  'connectionstring',
  'dsn',
  'dbpassword',
  'dbuser',
  'apikey',
  'privatekey',
  'accesskey',
  'hejisid',
  'hosthejisid',
]);

const SENSITIVE_SUFFIXES = [
  'password',
  'passwordhash',
  'passwd',
  'secret',
  'token',
  'cookie',
  'dsn',
  'connectionstring',
  'authorization',
];

function isSensitiveKey(key: string): boolean {
  const normalized = key.toLowerCase().replace(/[^a-z0-9]/g, '');
  if (!normalized) return false;
  if (SENSITIVE_KEYS.has(normalized)) return true;
  return SENSITIVE_SUFFIXES.some((suffix) => normalized.endsWith(suffix));
}

/** 对字符串中的连接串、凭据键值、Bearer 头部及 43 位会话/邀请凭证执行脱敏。 */
export function redactString(input: string): string {
  return input
    .replace(/\b(?:mysql|mariadb|postgres(?:ql)?|mongodb(?:\+srv)?|rediss?|amqps?):\/\/[^\s"'`<>]+/gi, '[REDACTED_DSN]')
    .replace(/\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+/gi, '$1 [REDACTED]')
    .replace(/"(cookie|set-cookie|x-csrf-token|csrfToken|password|passwordHash|secret|token|sid|dsn|connectionString)"\s*:\s*"[^"]*"/gi, '"$1":"[REDACTED]"')
    .replace(/(^|[\s;,&?])(cookie|set-cookie|x-csrf-token|authorization|heji_sid|__host-heji_sid|password|passwd|pwd|secret|token|db_password|db_user)\s*([:=])\s*([^\s;,&"'`]+)/gi, '$1$2$3[REDACTED]')
    .replace(/#[A-Za-z0-9_-]{16,}/g, '#[REDACTED]')
    .replace(/(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])/g, '[REDACTED_TOKEN]');
}

function sanitizeValue(value: unknown, depth: number, seen: WeakSet<object>): unknown {
  if (value === null || value === undefined) return value;
  if (typeof value === 'string') return redactString(value);
  if (typeof value === 'number' || typeof value === 'boolean') return value;
  if (typeof value === 'bigint') return value.toString();
  if (typeof value !== 'object') return String(value);

  if (seen.has(value)) return '[Circular]';
  if (depth >= 6) return '[Truncated]';
  seen.add(value);

  if (value instanceof Error) {
    const code = 'code' in value && (typeof value.code === 'string' || typeof value.code === 'number')
      ? String(value.code)
      : undefined;
    return {
      name: value.name,
      ...(code ? { code } : {}),
      message: redactString(value.message),
    };
  }

  if (Array.isArray(value)) {
    return value.map((item) => sanitizeValue(item, depth + 1, seen));
  }

  const out: Record<string, unknown> = {};
  for (const [key, item] of Object.entries(value)) {
    if (isSensitiveKey(key)) {
      out[key] = '[REDACTED]';
    } else {
      out[key] = sanitizeValue(item, depth + 1, seen);
    }
  }
  return out;
}

function sanitizeFields(fields?: Record<string, unknown>): Record<string, unknown> {
  if (!fields) return {};
  const result = sanitizeValue(fields, 0, new WeakSet<object>());
  return typeof result === 'object' && result !== null && !Array.isArray(result)
    ? (result as Record<string, unknown>)
    : {};
}

export function createLogger(options: LoggerOptions = {}): Logger {
  const write = options.write ?? ((line: string) => {
    process.stdout.write(`${line}\n`);
  });

  function emit(level: LogLevel, event: string, fields?: Record<string, unknown>) {
    const payload = {
      ...sanitizeFields(fields),
      ts: new Date().toISOString(),
      level,
      event: redactString(event),
    };
    write(JSON.stringify(payload));
  }

  return {
    info(event, fields) {
      emit('info', event, fields);
    },
    warn(event, fields) {
      emit('warn', event, fields);
    },
    error(event, fields) {
      emit('error', event, fields);
    },
    logRequest(entry) {
      const payload = {
        ts: new Date().toISOString(),
        level: entry.level,
        requestId: entry.requestId,
        method: entry.method,
        route: redactString(entry.route),
        status: entry.status,
        durationMs: entry.durationMs,
        errorCode: entry.errorCode,
      };
      write(JSON.stringify(payload));
    },
  };
}
