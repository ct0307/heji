import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

// 按当前 Compose 模板的缩进读取直属子块，不跨越同级键。
function yamlBlock(lines: string[], key: string, indent: number): string[] {
  const header = ' '.repeat(indent) + key + ':';
  const start = lines.indexOf(header);
  assert.ok(start >= 0, `缺少 ${key} 块`);
  assert.equal(lines.lastIndexOf(header), start, `重复的 ${key} 块`);
  let end = start + 1;
  while (end < lines.length && lines[end]!.startsWith(' '.repeat(indent + 1))) end++;
  return lines.slice(start + 1, end);
}

test('Dockerfile 使用多阶段 Node 24 slim、--ignore-scripts、--omit=dev 与非 root 用户', async () => {
  const dockerfile = await readFile(new URL('../../Dockerfile', import.meta.url), 'utf8');
  const dockerignore = await readFile(new URL('../../.dockerignore', import.meta.url), 'utf8');

  const baseStage = dockerfile.match(/FROM\s+node:24-slim\s+AS\s+base[\s\S]*?(?=FROM\s+)/)?.[0] ?? '';
  assert.doesNotMatch(baseStage, /ENV\s+NODE_ENV=production/, 'base 阶段不得设置 NODE_ENV=production 以免漏装前端 devDependencies');
  assert.match(dockerfile, /FROM\s+node:24-slim\s+AS\s+/);
  assert.match(dockerfile, /FROM\s+nginx:[^\s]+\s+AS\s+web/);
  assert.match(dockerfile, /npm\s+ci\s+--include=dev\s+--ignore-scripts/);
  assert.match(dockerfile, /--omit=dev/);
  assert.match(dockerfile, /FROM\s+base\s+AS\s+api[\s\S]*USER\s+node/);
  assert.match(dockerfile, /HEALTHCHECK\s+/);
  assert.match(dockerfile, /\/readyz/);
  assert.doesNotMatch(dockerfile, /COPY\s+\.env\b/);

  for (const ignored of ['.git', '.local', '.env', '**/.env', '**/.env.*', 'node_modules', 'tests']) {
    assert.match(dockerignore, new RegExp(`(^|\\r?\\n)${ignored.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(\\r?\\n|$)`));
  }
});

test('docker-compose.prod.yml 编排 mysql + api + nginx，含健康检查、重启策略、命名卷与最小端口暴露', async () => {
  const compose = await readFile(new URL('../../docker-compose.prod.yml', import.meta.url), 'utf8');
  const envExample = await readFile(new URL('../../deploy/.env.prod.example', import.meta.url), 'utf8');
  const readme = await readFile(new URL('../../deploy/README.md', import.meta.url), 'utf8');

  const lines = compose.split(/\r?\n/).map(line => line.replace(/\s+#.*$/, '').trimEnd())
    .filter(line => line && !line.startsWith('#'));
  const services = yamlBlock(lines, 'services', 0);
  const networks = yamlBlock(lines, 'networks', 0);
  for (const name of ['frontend', 'backend']) assert.ok(networks.includes(`  ${name}:`));
  for (const [service, expected] of Object.entries({
    mysql: ['backend'], api: ['backend', 'frontend'], nginx: ['frontend'],
  })) {
    const entries = yamlBlock(yamlBlock(services, service, 2), 'networks', 4);
    const actual = entries.map(line => {
      const match = /^      - (\w+)$/.exec(line);
      assert.ok(match, `${service} 网络列表格式异常`);
      return match[1]!;
    });
    assert.deepEqual(actual.sort(), expected, `${service} 网络归属错误`);
  }
  assert.match(compose, /image:\s*mysql:8/);
  assert.doesNotMatch(compose, /--default-authentication-plugin/);
  assert.match(compose, /SELECT 1/);
  assert.equal((compose.match(/restart:\s*unless-stopped/g) ?? []).length >= 3, true);
  assert.equal((compose.match(/healthcheck:/g) ?? []).length >= 3, true);
  assert.match(compose, /volumes:\s*[\s\S]*heji_mysql_data:/);
  assert.match(compose, /TRUSTED_PROXY_CIDRS:/);
  assert.match(compose, /HOST:\s*0\.0\.0\.0/);
  assert.doesNotMatch(compose, /"3306:3306"/);
  assert.doesNotMatch(compose, /"3001:3001"/);

  assert.match(envExample, /APP_DOMAIN=/);
  assert.match(envExample, /DB_NAME=/);
  assert.match(envExample, /REGISTRATION_MODE=/);
  assert.match(envExample, /DEMO_MODE_ENABLED=/);

  assert.match(readme, /cleanup-expired\.ts/);
  assert.match(readme, /HEJI_ALLOW_CLEANUP=yes/);
  assert.match(readme, /mysqldump/);
  assert.match(readme, /pipefail/);
  assert.match(readme, /--no-tablespaces/);
  assert.match(readme, /mysqldump[^\n]*--single-transaction/);
  assert.doesNotMatch(readme, /--routines/);
  assert.match(readme, /HEJI_ALLOW_MIGRATION=yes/);
  assert.match(readme, /migrate\.ts/);
});
