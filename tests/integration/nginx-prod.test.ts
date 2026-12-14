import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

test('生产安全响应头配置完整覆盖 HSTS、CSP、Referrer-Policy、X-Frame-Options 与 Permissions-Policy', async () => {
  const headers = await readFile(new URL('../../deploy/nginx/security-headers.conf', import.meta.url), 'utf8');

  assert.match(headers, /add_header\s+Strict-Transport-Security\s+"max-age=31536000[^"]*"\s+always;/);
  assert.match(headers, /add_header\s+Referrer-Policy\s+"no-referrer"\s+always;/);
  assert.match(headers, /add_header\s+X-Frame-Options\s+"DENY"\s+always;/);
  assert.match(headers, /add_header\s+X-Content-Type-Options\s+"nosniff"\s+always;/);
  assert.match(headers, /add_header\s+Permissions-Policy\s+"[^"]+"\s+always;/);

  const cspLine = headers.split('\n').find((line) => line.includes('Content-Security-Policy'));
  assert.ok(cspLine, '缺少 Content-Security-Policy');
  assert.match(cspLine, /default-src\s+'self'/);
  assert.match(cspLine, /script-src\s+'self'/);
  assert.match(cspLine, /object-src\s+'none'/);
  assert.match(cspLine, /frame-ancestors\s+'none'/);
  assert.match(cspLine, /img-src\s+'self'\s+data:/);
  assert.match(cspLine, /connect-src\s+'self'\s+wss:/);
  assert.doesNotMatch(cspLine, /unsafe-eval/);
});

test('生产 Nginx 模板涵盖 TLS 1.2/1.3、308 跳转、/ws、入口限流及防 add_header 继承丢失', async () => {
  const conf = await readFile(new URL('../../deploy/nginx/heji-prod.conf.template', import.meta.url), 'utf8');
  const readme = await readFile(new URL('../../deploy/README.md', import.meta.url), 'utf8');

  assert.match(conf, /listen\s+80;/);
  assert.match(conf, /location\s+\^~\s+\/\.well-known\/acme-challenge\//);
  assert.match(conf, /return\s+308\s+https:\/\//);

  assert.match(conf, /listen\s+443\s+ssl;/);
  assert.match(conf, /http2\s+on;/);
  assert.match(conf, /ssl_protocols\s+TLSv1\.2\s+TLSv1\.3;/);
  assert.match(conf, /server_tokens\s+off;/);

  assert.match(conf, /location\s+=\s+\/ws\s*\{/);
  assert.match(conf, /proxy_set_header\s+Upgrade\s+\$http_upgrade;/);
  assert.match(conf, /proxy_set_header\s+Connection\s+\$connection_upgrade;/);

  for (const endpoint of ['/api/v1/auth/register', '/api/v1/auth/login', '/api/v1/invitations/preview', '/api/v1/auth/demo']) {
    assert.match(conf, new RegExp(`location\\s+=\\s+${endpoint.replace(/\//g, '\\/')}\\s*\\{`));
  }
  assert.match(conf, /limit_req_status\s+429;/);
  assert.match(conf, /error_page\s+429\s+=\s+@json_429;/);
  assert.match(conf, /location\s+@json_429\s*\{[^}]*RATE_LIMITED/);

  // 确认脱敏日志不记 Cookie / Referer / Query
  const logLine = conf.split('\n').find((line) => /^\s*log_format\s/.test(line));
  assert.ok(logLine);
  assert.doesNotMatch(logLine, /\$http_cookie|\$http_referer|\$request_uri/);

  // 确认带有 add_header 的 location 都重新引入了 security-headers.conf，防止 Nginx 覆盖父级 add_header
  const securityIncludeMatches = conf.match(/include\s+\/etc\/nginx\/snippets\/security-headers\.conf;/g) ?? [];
  assert.ok(securityIncludeMatches.length >= 3, 'server 及带 Cache-Control 的静态 location 必须重复 include security-headers.conf');

  assert.match(readme, /nginx\s+-t/);
  assert.match(readme, /certbot|Let's Encrypt/i);
});
