import test from 'node:test';
import assert from 'node:assert/strict';
import type { AppearanceStorage } from '../../apps/web/src/appearance.ts';
import {
  AVATAR_PALETTES,
  LEDGER_COVER_STORAGE_KEY,
  defaultLedgerCover,
  memberAvatarPalette,
  memberInitial,
  resolveLedgerCover,
  saveLedgerCover,
} from '../../apps/web/src/ui-visuals.ts';

function memory(value: string | null = null): AppearanceStorage {
  const entries = new Map<string, string>();
  if (value !== null) entries.set(LEDGER_COVER_STORAGE_KEY, value);
  return {
    getItem: key => entries.get(key) ?? null,
    setItem: (key, next) => { entries.set(key, next); },
  };
}

test('头像色板有六组，按 UTF-8 字节级 FNV-1a 稳定取色，空名称取第一组', () => {
  assert.equal(AVATAR_PALETTES.length, 6);
  for (const name of ['小禾', 'alice', 'Bob', ' 张三 ', '🌿']) {
    const palette = memberAvatarPalette(name);
    assert.ok(AVATAR_PALETTES.includes(palette));
    assert.deepEqual(memberAvatarPalette(name), palette);
  }
  assert.equal(memberAvatarPalette('张三'), AVATAR_PALETTES[3]);
  assert.equal(memberAvatarPalette(' 张三 '), AVATAR_PALETTES[3]);
  assert.equal(memberAvatarPalette('李四'), AVATAR_PALETTES[5]);
  assert.equal(memberAvatarPalette('🦊小狐'), AVATAR_PALETTES[0]);
  assert.equal(memberAvatarPalette(''), AVATAR_PALETTES[0]);
});

test('头像首字支持中文和英文，忽略首尾空白', () => {
  assert.equal(memberInitial('小禾'), '小');
  assert.equal(memberInitial('alice'), 'A');
  assert.equal(memberInitial('  张三  '), '张');
  assert.equal(memberInitial(''), '?');
  assert.equal(memberInitial('   '), '?');
});

test('账本默认封面按关键词匹配', () => {
  const cases = [
    ['西湖', '🌿'], ['旅行', '🌿'],
    ['火锅', '🍲'], ['聚餐', '🍲'],
    ['合租', '🏠'], ['家', '🏠'],
    ['周末', '🏕️'], ['露营', '🏕️'],
    ['日常账本', '📒'],
  ] as const;
  for (const [name, cover] of cases) assert.equal(defaultLedgerCover(name), cover, name);
});

test('封面覆盖可保存、读取和替换，并按账本隔离', () => {
  const storage = memory();
  assert.equal(resolveLedgerCover('trip', '旅行', storage), '🌿');
  assert.equal(saveLedgerCover('trip', '✈️', storage), true);
  assert.equal(saveLedgerCover('meal', '☕', storage), true);
  assert.equal(resolveLedgerCover('trip', '旅行', storage), '✈️');
  assert.equal(saveLedgerCover('trip', '🎉', storage), true);
  assert.equal(resolveLedgerCover('trip', '旅行', storage), '🎉');
  assert.equal(resolveLedgerCover('meal', '聚餐', storage), '☕');
});

test('封面读写拒绝白名单以外的 Emoji', () => {
  const storage = memory('{"trip":"🐱"}');
  assert.equal(resolveLedgerCover('trip', '旅行', storage), '🌿');
  assert.equal(saveLedgerCover('trip', '✈️', storage), true);
  assert.equal(saveLedgerCover('trip', '🐱', storage), false);
  assert.equal(resolveLedgerCover('trip', '旅行', storage), '✈️');
});

test('封面数据损坏可自愈重建，存储不可用时安全回退', () => {
  const brokenJson = memory('{');
  assert.equal(resolveLedgerCover('trip', '旅行', brokenJson), '🌿');
  assert.equal(saveLedgerCover('trip', '✈️', brokenJson), true);
  assert.equal(resolveLedgerCover('trip', '旅行', brokenJson), '✈️');

  let writesAfterReadError = 0;
  const readError: AppearanceStorage = {
    getItem() { throw new Error('不可读取'); },
    setItem() { writesAfterReadError += 1; },
  };
  const writeError: AppearanceStorage = {
    getItem: () => null,
    setItem() { throw new Error('不可写入'); },
  };
  for (const storage of [readError, writeError, undefined]) {
    assert.equal(resolveLedgerCover('trip', '旅行', storage), '🌿');
    assert.equal(saveLedgerCover('trip', '✈️', storage), false);
  }
  assert.equal(writesAfterReadError, 0);
});
