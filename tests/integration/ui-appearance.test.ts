import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  APPEARANCE_STORAGE_KEY,
  THEME_COLORS,
  applyAppearance,
  loadAppearance,
  saveAppearance,
  type AppearanceStorage,
} from '../../apps/web/src/appearance.ts';
import { computeViewportMetrics } from '../../apps/web/src/viewport.ts';

function memory(value:string|null=null):AppearanceStorage{
  return {getItem:()=>value,setItem:(key,next)=>{assert.equal(key,APPEARANCE_STORAGE_KEY);value=next}};
}
test('没有界面偏好时默认A，非法或旧偏好也回退A',()=>{
  for(const value of [null,'','dark','A','C','invalid'])assert.equal(loadAppearance(memory(value)),'a');
  assert.equal(loadAppearance(),'a');
});
test('选择B后重新读取恢复B，也能切回A',()=>{
  const storage=memory();
  assert.equal(saveAppearance('b',storage),true);
  assert.equal(loadAppearance(storage),'b');
  assert.equal(saveAppearance('a',storage),true);
  assert.equal(loadAppearance(storage),'a');
});
test('浏览器禁止读取偏好时仍可使用默认界面',()=>{
  const storage:AppearanceStorage={getItem(){throw new Error('不可读取')},setItem(){}};
  assert.equal(loadAppearance(storage),'a');
});
test('选择C后持久化为小写c，重新读取恢复C',()=>{
  const storage=memory('b');
  assert.equal(saveAppearance('c',storage),true);
  assert.equal(storage.getItem(APPEARANCE_STORAGE_KEY),'c');
  assert.equal(loadAppearance(storage),'c');
});
test('四主题共用原有偏好，曜石黑可保存、恢复并切回默认',()=>{
  const storage=memory();
  for(const theme of ['a','b','c','d','a'] as const){
    assert.equal(saveAppearance(theme,storage),true);
    assert.equal(loadAppearance(storage),theme);
  }
});
test('无法保存时返回失败供界面提示，不能让切换抛出异常',()=>{
  const storage:AppearanceStorage={getItem:()=>null,setItem(){throw new Error('不可保存')}};
  assert.equal(saveAppearance('b',storage),false);
  assert.equal(saveAppearance('b'),false);
});

test('四套主题同步更新 theme-color 元标签且 PWA Manifest 与图标文件齐全', async () => {
  assert.deepEqual(THEME_COLORS, {
    a: '#0e3b32',
    b: '#f4f4f6',
    c: '#fff6e9',
    d: '#09090a',
  });

  let metaContent = '';
  const fakeDoc = {
    documentElement: { dataset: {} as Record<string, string> },
    querySelector(selector: string) {
      if (selector !== 'meta[name="theme-color"]') return null;
      return {
        setAttribute(name: string, value: string) {
          if (name === 'content') metaContent = value;
        },
      };
    },
  };

  for (const theme of ['a', 'b', 'c', 'd'] as const) {
    const applied = applyAppearance(theme, fakeDoc);
    assert.equal(applied, theme);
    assert.equal(fakeDoc.documentElement.dataset.interface, theme);
    assert.equal(metaContent, THEME_COLORS[theme]);
  }
  assert.equal(applyAppearance('invalid', fakeDoc), 'a');
  assert.equal(metaContent, '#0e3b32');

  const manifestRaw = await readFile(new URL('../../apps/web/public/manifest.webmanifest', import.meta.url), 'utf8');
  const manifest = JSON.parse(manifestRaw) as { name: string; display: string; icons: Array<{ src: string; type: string }> };
  assert.equal(manifest.display, 'standalone');
  assert.ok(manifest.icons.some((i) => i.src === '/icons/icon.svg'));
  assert.ok(manifest.icons.some((i) => i.src === '/icons/icon-192.png'));
  assert.ok(manifest.icons.some((i) => i.src === '/icons/icon-512.png'));

  const svg = await readFile(new URL('../../apps/web/public/icons/icon.svg', import.meta.url), 'utf8');
  assert.match(svg, /<svg\b/);
  for (const [pngPath, expectedSize] of [
    ['../../apps/web/public/icons/icon-192.png', 192],
    ['../../apps/web/public/icons/icon-512.png', 512],
    ['../../apps/web/public/icons/apple-touch-icon.png', 180],
  ] as const) {
    const buf = await readFile(new URL(pngPath, import.meta.url));
    assert.deepEqual([...buf.subarray(0, 8)], [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    assert.equal(buf.toString('ascii', 12, 16), 'IHDR');
    assert.equal(buf.readUInt32BE(16), expectedSize);
    assert.equal(buf.readUInt32BE(20), expectedSize);
  }
});

test('visualViewport 软键盘收起与弹出高度计算正确，且双指放大不误判为键盘弹出', () => {
  const closed = computeViewportMetrics(844, 844, 0, 1);
  assert.equal(closed.keyboardOpen, false);
  assert.equal(closed.keyboardInset, 0);
  assert.equal(closed.visualHeight, 844);

  const opened = computeViewportMetrics(844, 520, 0, 1);
  assert.equal(opened.keyboardOpen, true);
  assert.equal(opened.keyboardInset, 324);
  assert.equal(opened.visualHeight, 520);

  const pinched = computeViewportMetrics(844, 422, 0, 2);
  assert.equal(pinched.keyboardOpen, false);
  assert.equal(pinched.keyboardInset, 0);
});
