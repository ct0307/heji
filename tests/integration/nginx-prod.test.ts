import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

interface Block {
  name: string;
  directives: string[];
  children: Block[];
}

// 模板的块边界各占一行，忽略指令中 JSON 和环境变量自带的花括号。
function parseTemplate(conf: string): Block {
  const root: Block = { name: '', directives: [], children: [] };
  const stack = [root];
  for (const raw of conf.split('\n')) {
    const line = raw.split('#')[0]!.trim();
    if (!line) continue;
    const current = stack.at(-1)!;
    if (line === '}') {
      assert.ok(stack.length > 1, '多余的右花括号');
      stack.pop();
    } else if (line.endsWith('{')) {
      const child: Block = { name: line.slice(0, -1).trim().replace(/\s+/g, ' '), directives: [], children: [] };
      current.children.push(child);
      stack.push(child);
    } else {
      current.directives.push(line);
    }
  }
  assert.equal(stack.length, 1, '存在未闭合的配置块');
  return root;
}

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

  const https = parseTemplate(conf).children.find(block =>
    block.name === 'server' && block.directives.some(line => /^listen\s+443\s+ssl;/.test(line)));
  assert.ok(https, '缺少 HTTPS server');
  const server = https.directives.join('\n');
  const security = /^include\s+\/etc\/nginx\/snippets\/security-headers\.conf;$/m;
  assert.match(server, security, 'HTTPS server 直属层缺少安全头');
  assert.match(server, /http2\s+on;/);
  assert.match(server, /ssl_protocols\s+TLSv1\.2\s+TLSv1\.3;/);
  assert.match(server, /server_tokens\s+off;/);

  const location = (name: string) => {
    const matches = https.children.filter(block => block.name === 'location ' + name);
    assert.equal(matches.length, 1, `应有唯一 location ${name}`);
    return matches[0]!.directives.join('\n');
  };
  const wsBlock = location('= /ws');
  assert.match(wsBlock, /proxy_http_version\s+1\.1;/);
  assert.match(wsBlock, /proxy_set_header\s+Upgrade\s+\$http_upgrade;/);
  assert.match(wsBlock, /proxy_set_header\s+Connection\s+\$connection_upgrade;/);
  assert.match(wsBlock, /proxy_read_timeout\s+1h;/);

  const zones = [...conf.matchAll(/limit_req_zone\s+[^\n;]*rate=([^\s;]+);/g)];
  assert.equal(zones.length, 4);
  for (const [, rate] of zones) {
    assert.match(rate!, /^\d+r\/[sm]$/, `Nginx 仅支持 r/s 或 r/m 速率单位，发现非法速率: ${rate}`);
  }

  for (const [endpoint, zone] of [
    ['/api/v1/auth/register', 'heji_auth_register'],
    ['/api/v1/auth/login', 'heji_auth_login'],
    ['/api/v1/invitations/preview', 'heji_invite_preview'],
    ['/api/v1/auth/demo', 'heji_demo_sandbox'],
  ] as const) {
    const block = location('= ' + endpoint);
    assert.match(block, /^include\s+\/etc\/nginx\/snippets\/proxy-headers\.conf;$/m);
    assert.match(block, new RegExp(`limit_req\\s+zone=${zone}\\b`));
  }
  assert.match(location('^~ /api/'), /^include\s+\/etc\/nginx\/snippets\/proxy-headers\.conf;$/m);
  assert.match(server, /limit_req_status\s+429;/);
  assert.match(server, /error_page\s+429\s+=\s+@json_429;/);
  assert.match(server, /error_page\s+413\s+=\s+@json_413;/);
  assert.match(location('@json_429'), /RATE_LIMITED/);
  assert.match(location('@json_413'), /INVALID_REQUEST/);

  // 确认脱敏日志不记 Cookie / Referer / Query
  const logLine = conf.split('\n').find((line) => /^\s*log_format\s/.test(line));
  assert.ok(logLine);
  assert.doesNotMatch(logLine, /\$http_cookie|\$http_referer|\$request_uri/);

  for (const name of ['~* \\.(?:js|css|woff2|png|svg|ico)$', '= /manifest.webmanifest', '= /index.html', '@json_429', '@json_413']) {
    assert.match(location(name), security, `location ${name} 缺少直属安全头引用`);
  }
  // API 与首页回退默认继承 server 安全头，新增 add_header 时必须在本块重新引用。
  const proxy = await readFile(new URL('../../deploy/nginx/proxy-headers.conf', import.meta.url), 'utf8');
  assert.doesNotMatch(proxy, /^\s*add_header\s/m);
  assert.match(location('/'), /try_files/);
  for (const child of https.children) {
    const body = child.directives.join('\n');
    if (/^add_header\s/m.test(body)) assert.match(body, security, child.name);
  }

  assert.match(readme, /nginx\s+-t/);
  assert.match(readme, /proxy-headers\.conf/);
  assert.match(readme, /certbot|Let's Encrypt/i);
});
