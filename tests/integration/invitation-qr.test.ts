import assert from 'node:assert/strict';
import test from 'node:test';
import { encode } from 'uqr';
import { buildInvitationQr, isLoopbackOrigin } from '../../apps/web/src/invitation-qr.ts';

const origin = 'http://127.0.0.1:5174';
const token = 'Ab0_-'.repeat(8) + 'xyz';
const link = `${origin}/join#${token}`;

test('邀请二维码与原始链接的编码矩阵逐模块一致，保留四圈静区', () => {
  const qr = buildInvitationQr(link, origin);
  assert.ok(qr);
  const expected = encode(link, { ecc: 'M', border: 4 });
  assert.ok(qr.size > 21);
  assert.equal(qr.size, expected.size);
  assert.equal(qr.isLoopback, true);
  assert.ok(/^(?:M\d+ \d+h1v1h-1z)+$/.test(qr.path), '路径仅能包含二维码模块指令');

  const points = Array.from(qr.path.matchAll(/M(\d+) (\d+)h1v1h-1z/g),
    ([, x, y]) => [Number(x), Number(y)] as const);
  const expectedPoints = expected.data.flatMap((row, y) =>
    row.flatMap((black, x) => black ? [[x, y]] : []));
  assert.deepEqual(points, expectedPoints);
  for (const [x, y] of points) {
    assert.ok(x >= 4 && y >= 4 && x < qr.size - 4 && y < qr.size - 4);
  }
  assert.equal(JSON.stringify(qr).includes(token), false);
  assert.equal(/https?/i.test(JSON.stringify(qr)), false);
});

test('二维码区分不同邀请，并拒绝带首尾空白的链接', () => {
  const qr = buildInvitationQr(link, origin);
  const padded = buildInvitationQr(` \t\n${link}\r\n `, origin);
  const other = buildInvitationQr(`${origin}/join#${token.slice(0, -1)}A`, origin);
  assert.ok(qr && other);
  assert.equal(padded, null);
  assert.ok(qr.path !== other.path, '不同邀请应生成不同路径');
  const lan = 'http://192.168.1.20:5174';
  assert.equal(buildInvitationQr(`${lan}/join#${token}`, lan)?.isLoopback, false);
});

test('跨源、错误路径、查询、非法凭证或来源的链接安全降级', () => {
  for (const [value, source] of [
    [`https://heji.example.com/join#${token}`, origin],
    [`${origin}/books#${token}`, origin],
    [`${origin}/books/../join#${token}`, origin],
    [`${origin}/join?x=1#${token}`, origin],
    [`${origin}/join?#${token}`, origin],
    [`${origin}/join#${token.slice(1)}`, origin],
    [`${origin}/join#${token.slice(0, -1)}+`, origin],
    [`/join#${token}`, origin],
    [link, 'invalid-url'],
    [link, ''],
    [link, `${origin}\t`],
  ] as const) assert.equal(buildInvitationQr(value, source) === null, true);
});

test('二维码拒绝可被 URL 规范化的非法来源且不抛异常', () => {
  for (const source of [
    'http://127.0.0.1:5174\\',
    'http://127.0.0.1:5174\\books\\..',
    'http://@127.0.0.1:5174',
    origin + '?',
    origin + '#',
  ]) {
    assert.doesNotThrow(() => assert.equal(buildInvitationQr(link, source), null, source));
  }
});

test('回环、本机绑定及无效来源均视为仅本机可用', () => {
  for (const source of [
    'http://127.0.0.1:5174', 'http://127.0.1.1:5174', 'http://127.255.255.254',
    'http://localhost:5174', 'http://sub.localhost:5174', 'http://LOCALHOST.',
    'http://SUB.LocalHost.:5174', 'http://0.0.0.0:5174', 'http://[::1]:5174',
    'http://[0:0:0:0:0:0:0:1]:5174', 'http://[::]:5174', 'http://[::ffff:127.0.0.1]',
    'http://[::ffff:7f00:1]', 'http://[::ffff:7fff:fffe]', '', ' ', 'invalid-url',
    'http://heji.example.com\n', 'file:///join', 'https://heji.example.com/join',
  ]) assert.equal(isLoopbackOrigin(source), true, source);

  for (const source of [
    'https://heji.example.com', 'http://192.168.1.20:5174', 'https://10.0.0.5:8443',
    'https://127.example.com', 'https://localhost.example.com', 'http://[::ffff:192.168.1.20]',
  ]) assert.equal(isLoopbackOrigin(source), false, source);
});
