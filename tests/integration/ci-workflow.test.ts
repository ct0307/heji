import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

test('GitHub Actions CI 工作流遵循最小权限、--ignore-scripts、全量测试构建、OpenAPI 无漂移与 Playwright 隔离回归', async () => {
  const raw = await readFile(new URL('../../.github/workflows/ci.yml', import.meta.url), 'utf8');
  const lines = raw.split(/\r?\n/).map(line => line.trimEnd())
    .filter(line => line && !line.trimStart().startsWith('#'));
  const yml = lines.join('\n');

  // 按缩进取顶层权限块，同时排除重复声明和作业级覆盖。
  const permissions = lines.filter(line => /(?:^|[\s{,])['"]?permissions['"]?\s*:/.test(line));
  assert.deepEqual(permissions, ['permissions:']);
  const entries = [];
  for (const line of lines.slice(lines.indexOf('permissions:') + 1)) {
    if (!line.startsWith(' ')) break;
    entries.push(line.trim());
  }
  assert.deepEqual(entries, ['contents: read']);
  assert.doesNotMatch(yml, /['"]?continue-on-error['"]?\s*:\s*['"]?true\b/i);
  assert.match(yml, /\bpush:/);
  assert.match(yml, /\bpull_request:/);
  assert.match(yml, /runs-on:\s*ubuntu-24\.04/);
  assert.match(yml, /node-version:\s*['"]?24['"]?/);
  assert.match(yml, /cache:\s*['"]?npm['"]?/);

  const steps = yml.split(/\n      - name: /).slice(1)
    .map(step => step.split(/\n(?= {0,6}\S)/)[0] ?? '');
  const checkout = steps.find(step => /^        uses: actions\/checkout@v4$/m.test(step));
  assert.ok(checkout);
  assert.match(checkout, /^        with:\n          persist-credentials: false$/m);
  const cache = steps.find(step => /^        uses: actions\/cache@v4$/m.test(step));
  assert.ok(cache);
  assert.match(cache, /^          path: ~\/\.cache\/ms-playwright$/m);
  assert.match(cache, /^          key: .*-playwright-1\.58\.0(?:-|$)/m);

  // 只取步骤直属的 run 命令，完整匹配关键脚本，防止追加 || true。
  const runs = steps.flatMap(step => {
    const match = /^        run: (.+)$/m.exec(step);
    if (!match) return [];
    assert.ok(match[1]);
    assert.doesNotMatch(step, /^        if:|cache-hit/m);
    if (match[1] !== '|') return [match[1]];
    return [step.slice(match.index + match[0].length + 1)
      .split(/\n(?= {0,9}\S)/)[0]?.replace(/^ {10}/gm, '') ?? ''];
  });
  for (const command of [
    'npm ci --ignore-scripts', 'npm test', 'npm run build',
    'python -m pip install playwright==1.58.0',
  ]) assert.ok(runs.includes(command), command);
  assert.ok(runs.includes('node docs/api/generate.mjs\ngit diff --exit-code docs/api/openapi.json'));
  assert.ok(runs.includes('python -m playwright install chromium\npython -m playwright install-deps chromium'));

  const browser = runs.find(run => run.startsWith('set -euo pipefail\n'));
  assert.ok(browser);
  const loop = /^for suite in (.+); do\n((?:  .+\n)+)done$/m.exec(browser.replace(/\\\n +/g, ''));
  assert.ok(loop?.[1] && loop[2]);
  assert.deepEqual(loop[1].split(/\s+/).sort(), [
    'tests/web/pwa-mobile-ui.py',
    'tests/web/demo-sandbox-ui.py',
    'tests/web/account-settings-ui.py',
    'tests/web/ui-polish-ux-ui.py',
    'tests/web/mobile-book-navigation-ui.py',
    'tests/web/expense-quick-entry-ui.py',
    'tests/web/invitation-join-ui.py',
  ].sort());
  assert.match(loop[2], /^  python -u -X utf8 "\$\{suite\}" --origin http:\/\/127\.0\.0\.1:5174$/m);

  assert.doesNotMatch(yml, /pull_request_target|write-all|\$\{\{\s*secrets\./);
});
