import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

test('GitHub Actions CI 工作流遵循最小权限、--ignore-scripts、全量测试构建、OpenAPI 无漂移与 Playwright 隔离回归', async () => {
  const yml = await readFile(new URL('../../.github/workflows/ci.yml', import.meta.url), 'utf8');

  assert.match(yml, /^permissions:\s*\r?\n\s+contents:\s*read\b/m);
  assert.match(yml, /\bpush:/);
  assert.match(yml, /\bpull_request:/);
  assert.match(yml, /node-version:\s*['"]?24['"]?/);
  assert.match(yml, /cache:\s*['"]?npm['"]?/);
  assert.match(yml, /npm ci --ignore-scripts/);
  assert.match(yml, /npm test/);
  assert.match(yml, /npm run build/);
  assert.match(yml, /node docs\/api\/generate\.mjs/);
  assert.match(yml, /git diff --exit-code docs\/api\/openapi\.json/);
  assert.match(yml, /actions\/cache@v4/);
  assert.match(yml, /ms-playwright/);

  for (const script of [
    'tests/web/pwa-mobile-ui.py',
    'tests/web/demo-sandbox-ui.py',
    'tests/web/account-settings-ui.py',
    'tests/web/ui-polish-ux-ui.py',
    'tests/web/mobile-book-navigation-ui.py',
    'tests/web/expense-quick-entry-ui.py',
    'tests/web/invitation-join-ui.py',
  ]) {
    assert.match(yml, new RegExp(script.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));
  }

  assert.doesNotMatch(yml, /pull_request_target|write-all|\$\{\{\s*secrets\./);
});
