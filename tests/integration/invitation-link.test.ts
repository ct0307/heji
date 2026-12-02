import test from 'node:test';
import assert from 'node:assert/strict';
import { invitationTokenFromLink } from '../../apps/web/src/invitation-link.ts';

const token = 'Ab0_-'.repeat(8) + 'xyz';
const origin = 'http://127.0.0.1:5174';
const link = `${origin}/join#${token}`;

function assertRejected(value: string, expectedOrigin = origin): void {
  assert.doesNotThrow(() => {
    assert.equal(invitationTokenFromLink(value, expectedOrigin) === null, true);
  });
}

test('合法同源绝对链接返回精确凭证，支持 HTTPS、端口及首尾空白', () => {
  const cases = [
    [link, origin],
    [`https://example.com/join#${token}`, 'https://example.com'],
    [`https://example.com:8443/join#${token}`, 'https://example.com:8443'],
    [`http://example.com:80/join#${token}`, 'http://example.com'],
    [`http://example.com/join#${token}`, 'http://example.com:80'],
    [`https://example.com:443/join#${token}`, 'https://example.com'],
    [`https://example.com/join#${token}`, 'https://example.com:443/'],
    [` \t\n${link}\r\n `, origin],
  ] as const;
  for (const [value, expectedOrigin] of cases) {
    assert.equal(invitationTokenFromLink(value, expectedOrigin), token);
  }
});

test('外站、不同端口或协议以及用户信息均严格返回 null 且不抛异常', () => {
  for (const value of [
    `http://example.com:5174/join#${token}`,
    `http://127.0.0.1:5175/join#${token}`,
    `https://127.0.0.1:5174/join#${token}`,
    `http://user:pass@127.0.0.1:5174/join#${token}`,
    `http://user@127.0.0.1:5174/join#${token}`,
    `http://:pass@127.0.0.1:5174/join#${token}`,
  ]) assertRejected(value);
});

test('错误路径、相对路径、纯凭证及非 HTTP(S) 链接均被拒绝', () => {
  for (const path of ['/', '/books', '/join/', '/JOIN', '//join', '/join/extra']) {
    assertRejected(`${origin}${path}#${token}`);
  }
  for (const value of [
    `/join#${token}`, `//127.0.0.1:5174/join#${token}`, token,
    `javascript:join#${token}`, `file:///join#${token}`, '', '   ', 'http://[',
  ]) assertRejected(value);
});

test('查询参数和孤立查询分隔符均被拒绝', () => {
  for (const query of ['?a=1', '?', '?a=1?']) {
    assertRejected(`${origin}/join${query}#${token}`);
  }
});

for (const [name, path] of [
  ['父级点段', '/books/../join'],
  ['当前点段', '/./join'],
  ['小写编码点段', '/books/%2e%2e/join'],
  ['大写编码点段', '/books/%2E%2E/join'],
  ['点段与编码路径字符', '/./%6aoin'],
  ['反斜杠', '\\join'],
] as const) {
  test(`原始路径包含${name}时严格返回 null 且不抛异常`, () => {
    assertRejected(`${origin}${path}#${token}`);
  });
}

for (const [name, prefix] of [
  ['主机内部制表符', 'http://127.0.0.\t1:5174/join'],
  ['路径内部换行符', `${origin}/jo\nin`],
  ['路径内部回车符', `${origin}/jo\rin`],
  ['协议内部制表符', 'ht\ttp://127.0.0.1:5174/join'],
  ['协议分界内部换行符', 'http:\n//127.0.0.1:5174/join'],
  ['主机路径分界内部回车符', `${origin}\r/join`],
] as const) {
  test(`链接包含${name}时严格返回 null 且不抛异常`, () => {
    assertRejected(`${prefix}#${token}`);
  });
}

for (const [name, expectedOrigin] of [
  ['主机内部制表符', 'http://127.0.0.\t1:5174'],
  ['协议内部换行符', 'ht\ntp://127.0.0.1:5174'],
  ['协议分界内部回车符', 'http:\r//127.0.0.1:5174'],
  ['开头制表符', `\t${origin}`],
  ['末尾制表符', `${origin}\t`],
  ['末尾换行符', `${origin}\n`],
  ['末尾回车符', `${origin}\r`],
] as const) {
  test(`origin 包含${name}时严格返回 null 且不抛异常`, () => {
    assertRejected(link, expectedOrigin);
  });
}

test('链接原文内部及原始 origin 的任何 ASCII 控制字符均被拒绝', () => {
  for (const code of [...Array.from({ length: 32 }, (_, index) => index), 127]) {
    const character = String.fromCharCode(code);
    assertRejected(`${origin}/jo${character}in#${token}`);
    assertRejected(link, `${origin}${character}`);
  }
});

test('缺失或非法 hash 严格返回 null 且不泄露凭证', () => {
  assertRejected(`${origin}/join`);
  for (const hash of [
    '', token.slice(1), `${token}a`,
    ...['+', '/', '=', ' ', '中', '#', '%61'].map(character => token.slice(0, -1) + character),
    ...['\t', '\n', '\r'].map(character => token.slice(0, 20) + character + token.slice(20)),
  ]) assertRejected(`${origin}/join#${hash}`);
});

test('空值、非法协议、路径、查询、hash 或凭据 origin 均被拒绝且不抛异常', () => {
  for (const expectedOrigin of [
    '', ' ', 'null', 'http://[', '/join',
    `${origin}/path`, `${origin}?a=1`, `${origin}?`, `${origin}#fragment`, `${origin}#`,
    'ftp://127.0.0.1:5174', 'file:///join', 'javascript:join',
    'http://user:pass@127.0.0.1:5174', 'http://user@127.0.0.1:5174',
    'http://:pass@127.0.0.1:5174',
  ]) assertRejected(link, expectedOrigin);
});
