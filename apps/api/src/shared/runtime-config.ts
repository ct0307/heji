import { isIPv4, isIPv6 } from 'node:net';

export type RegistrationMode = 'open' | 'closed';

export interface ApiRuntimeConfig {
  host: string;
  port: number;
  origin: string;
  secureCookies: boolean;
  drainDelayMs: number;
  trustProxy: boolean;
  trustProxyHops: number;
  trustedProxyCidrs: string[];
  maxActiveBooksPerUser: number;
  maxActiveInvitationsPerBook: number;
  registrationMode: RegistrationMode;
  demoModeEnabled: boolean;
}

const DEFAULT_LOOPBACK_CIDRS = ['127.0.0.1/32', '::1/128'];

interface ParsedCidr {
  family: 4 | 6;
  network: bigint;
  mask: bigint;
}

function parseIntEnv(raw: string | undefined, fallback: number, name: string, min: number, max: number): number {
  if (raw === undefined || raw.trim() === '') return fallback;
  if (!/^-?\d+$/.test(raw.trim())) throw new Error(`${name}须为${min}至${max}的整数`);
  const parsed = Number(raw.trim());
  if (!Number.isSafeInteger(parsed) || parsed < min || parsed > max) {
    throw new Error(`${name}须为${min}至${max}的整数`);
  }
  return parsed;
}

function parseBoolEnv(raw: string | undefined, fallback: boolean, name: string): boolean {
  if (raw === undefined || raw.trim() === '') return fallback;
  const val = raw.trim().toLowerCase();
  if (val === 'true' || val === '1' || val === 'yes') return true;
  if (val === 'false' || val === '0' || val === 'no') return false;
  throw new Error(`${name}须为布尔值`);
}

function ipv4ToBigInt(ip: string): bigint {
  const parts = ip.split('.').map(Number);
  return (
    (BigInt(parts[0]!) << 24n) |
    (BigInt(parts[1]!) << 16n) |
    (BigInt(parts[2]!) << 8n) |
    BigInt(parts[3]!)
  );
}

function ipv6ToBigInt(rawIp: string): bigint {
  let ip = rawIp.split('%')[0]!;
  if (ip.includes('.')) {
    const lastColon = ip.lastIndexOf(':');
    if (lastColon === -1) throw new Error(`无效IPv6地址: ${rawIp}`);
    const v4Tail = ip.slice(lastColon + 1);
    if (!isIPv4(v4Tail)) throw new Error(`无效IPv6地址: ${rawIp}`);
    const v4 = ipv4ToBigInt(v4Tail);
    const hi = ((v4 >> 16n) & 0xffffn).toString(16);
    const lo = (v4 & 0xffffn).toString(16);
    ip = `${ip.slice(0, lastColon + 1)}${hi}:${lo}`;
  }
  const halves = ip.split('::');
  if (halves.length > 2) throw new Error(`无效IPv6地址: ${rawIp}`);
  const left = halves[0] ? halves[0].split(':') : [];
  const right = halves[1] ? halves[1].split(':') : [];
  if (left.some((g) => !/^[0-9a-fA-F]{1,4}$/.test(g)) || right.some((g) => !/^[0-9a-fA-F]{1,4}$/.test(g))) {
    throw new Error(`无效IPv6地址: ${rawIp}`);
  }
  const missing = 8 - left.length - right.length;
  if (missing < 0 || (halves.length === 1 && missing !== 0)) throw new Error(`无效IPv6地址: ${rawIp}`);
  const groups = [...left, ...Array<string>(missing).fill('0'), ...right];
  let result = 0n;
  for (const group of groups) {
    result = (result << 16n) | BigInt(parseInt(group, 16));
  }
  return result;
}

function normalizeIp(ip: string): { family: 4 | 6; value: bigint } | undefined {
  const trimmed = ip.trim();
  if (!trimmed) return undefined;
  if (isIPv4(trimmed)) return { family: 4, value: ipv4ToBigInt(trimmed) };
  if (trimmed.toLowerCase().startsWith('::ffff:')) {
    const tail = trimmed.slice(7);
    if (isIPv4(tail)) return { family: 4, value: ipv4ToBigInt(tail) };
  }
  if (isIPv6(trimmed)) return { family: 6, value: ipv6ToBigInt(trimmed) };
  return undefined;
}

function parseCidrRule(entry: string): ParsedCidr {
  const trimmed = entry.trim();
  const slashIndex = trimmed.indexOf('/');
  const ipPart = slashIndex === -1 ? trimmed : trimmed.slice(0, slashIndex);
  const prefixPart = slashIndex === -1 ? undefined : trimmed.slice(slashIndex + 1);

  const normalized = normalizeIp(ipPart);
  if (!normalized) throw new Error(`TRUSTED_PROXY_CIDRS 包含无效IP或CIDR: ${entry}`);

  const maxBits = normalized.family === 4 ? 32 : 128;
  let prefix = maxBits;
  if (prefixPart !== undefined) {
    if (!/^\d+$/.test(prefixPart)) throw new Error(`TRUSTED_PROXY_CIDRS 掩码无效: ${entry}`);
    prefix = parseIntEnv(prefixPart, maxBits, 'CIDR掩码', 0, maxBits);
  }
  const shift = BigInt(maxBits - prefix);
  const fullMask = normalized.family === 4 ? 0xffffffffn : (1n << 128n) - 1n;
  const mask = prefix === 0 ? 0n : (fullMask << shift) & fullMask;
  return {
    family: normalized.family,
    network: normalized.value & mask,
    mask,
  };
}

/** 构造可信代理匹配函数：同时约束最大代理跳数与合法代理 CIDR 白名单，防止伪造 X-Forwarded-For 绕过限流。 */
export function createTrustProxyPredicate(
  hops = 1,
  cidrs: readonly string[] = DEFAULT_LOOPBACK_CIDRS,
): (ip: string, index: number) => boolean {
  if (!Number.isInteger(hops) || hops < 0 || hops > 10) {
    throw new Error('TRUST_PROXY_HOPS须为0至10的整数');
  }
  const rules = cidrs.map(parseCidrRule);
  return (ip: string, index: number) => {
    if (index >= hops) return false;
    const addr = normalizeIp(ip);
    if (!addr) return false;
    return rules.some((rule) => rule.family === addr.family && (addr.value & rule.mask) === rule.network);
  };
}

export function parseApiRuntimeConfig(env: Record<string, string | undefined>): ApiRuntimeConfig {
  const host = (env.HOST ?? '127.0.0.1').trim();
  if (!host || /\s/.test(host)) throw new Error('HOST配置无效');

  const port = parseIntEnv(env.PORT, 3001, 'PORT', 1, 65535);
  const origin = env.APP_ORIGIN ?? 'http://127.0.0.1:5174';
  const secureCookies = env.NODE_ENV === 'production';
  if (new URL(origin).origin !== origin || (secureCookies && !origin.startsWith('https://'))) {
    throw new Error('APP_ORIGIN配置无效');
  }

  const drainDelayMs = parseIntEnv(env.DRAIN_DELAY_MS, 0, 'DRAIN_DELAY_MS', 0, 30000);
  const trustProxy = parseBoolEnv(env.TRUST_PROXY, secureCookies, 'TRUST_PROXY');
  const trustProxyHops = parseIntEnv(env.TRUST_PROXY_HOPS, 1, 'TRUST_PROXY_HOPS', 0, 10);

  const rawCidrs = env.TRUSTED_PROXY_CIDRS?.trim();
  const trustedProxyCidrs = rawCidrs
    ? rawCidrs.split(',').map((item) => item.trim())
    : [...DEFAULT_LOOPBACK_CIDRS];
  if (trustedProxyCidrs.length === 0 || trustedProxyCidrs.some((item) => item.length === 0)) {
    throw new Error('TRUSTED_PROXY_CIDRS不能为空或包含空条目');
  }
  for (const cidr of trustedProxyCidrs) parseCidrRule(cidr);

  const maxActiveBooksPerUser = parseIntEnv(env.MAX_ACTIVE_BOOKS_PER_USER, 20, 'MAX_ACTIVE_BOOKS_PER_USER', 1, 1000);
  const maxActiveInvitationsPerBook = parseIntEnv(
    env.MAX_ACTIVE_INVITATIONS_PER_BOOK,
    5,
    'MAX_ACTIVE_INVITATIONS_PER_BOOK',
    1,
    100,
  );

  const rawRegMode = (env.REGISTRATION_MODE ?? 'open').trim().toLowerCase();
  if (rawRegMode !== 'open' && rawRegMode !== 'closed') {
    throw new Error('REGISTRATION_MODE须为open或closed');
  }
  const demoModeEnabled = parseBoolEnv(env.DEMO_MODE_ENABLED, false, 'DEMO_MODE_ENABLED');

  return {
    host,
    port,
    origin,
    secureCookies,
    drainDelayMs,
    trustProxy,
    trustProxyHops,
    trustedProxyCidrs,
    maxActiveBooksPerUser,
    maxActiveInvitationsPerBook,
    registrationMode: rawRegMode,
    demoModeEnabled,
  };
}
