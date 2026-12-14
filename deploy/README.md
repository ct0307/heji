# 合记（Heji）生产部署与 Nginx 运维说明

本目录同时保留本机回环验收配置（`heji-dev.conf`、`heji-local-https.conf`，勿删改）与公网 Docker/HTTPS 模板（`heji-prod.conf.template`、`security-headers.conf`）。

## 1. Nginx 生产模板说明

- **TLS 与跳转**：80 端口仅放行 `/.well-known/acme-challenge/`（Let's Encrypt HTTP-01 校验），其余请求全部 `308` 跳转 HTTPS；443 启用 `http2` 与 `TLSv1.2 TLSv1.3`。
- **WebSocket 与入口限流**：`/ws` 显式透传 `Upgrade` / `Connection` 与 1 小时读超时；`/api/v1/auth/login`、`/api/v1/auth/register`、`/api/v1/invitations/preview`、`/api/v1/auth/demo` 配置独立 `limit_req_zone`，超限统一返回 JSON `429 RATE_LIMITED`。
- **安全响应头（防覆盖）**：`security-headers.conf` 提供 `Strict-Transport-Security`、`Content-Security-Policy`（`default-src 'self'`、禁用 `unsafe-eval`、允许本地 SVG 与 `wss:`）、`Referrer-Policy: no-referrer`（防 `/join#<token>` 外泄）、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Permissions-Policy`，并在所有声明 `Cache-Control` 的子 `location` 重复 `include`。
- **日志脱敏**：`log_format heji_json` 不记录 `$http_cookie`、`$http_referer` 或带查询串的 `$request_uri`。

## 2. 校验 Nginx 语法（`nginx -t`）

在已安装 Nginx（或容器内）的 Linux 主机上，先将安全头与反向代理片段复制到 `/etc/nginx/snippets/`，再用 `envsubst` 渲染模板后执行语法校验：

```bash
install -d -m 755 /etc/nginx/snippets
cp deploy/nginx/security-headers.conf deploy/nginx/proxy-headers.conf /etc/nginx/snippets/
export APP_DOMAIN=ledger.example.com
export API_UPSTREAM=api:3001
envsubst '${APP_DOMAIN} ${API_UPSTREAM}' \
  < deploy/nginx/heji-prod.conf.template \
  > /etc/nginx/conf.d/default.conf
nginx -t
```

## 3. Let's Encrypt 首次签发与自动续期

1. 首次启动前先用临时自签证书或仅 HTTP-01 验证块启动 Nginx，再执行 Certbot Webroot 签发：

```bash
docker run --rm \
  -v heji_certbot_www:/var/www/certbot \
  -v heji_letsencrypt:/etc/letsencrypt \
  certbot/certbot certonly --webroot \
  -w /var/www/certbot \
  -d ledger.example.com \
  --email you@example.com --agree-tos --no-eff-email
```

2. 证书就绪后重载 Nginx：`docker compose -f docker-compose.prod.yml exec nginx nginx -s reload`。
3. 宿主机 crontab 建议每日凌晨执行 `certbot renew --quiet` 并在 `--deploy-hook` 中触发 `nginx -s reload`。

## 4. Docker Compose 生产编排（单机 Linux）

### 4.1 准备环境与首次迁移

```bash
cp deploy/.env.prod.example .env.prod
chmod 600 .env.prod
# 编辑 .env.prod 填写 APP_DOMAIN 与强随机数据库口令

# 先拉起 MySQL 并等待 healthy
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d mysql

# 在首次初始化空库时使用受控迁移入口（内置 schema_migrations 校验和登记与防混库保护）：
# 说明：database/scripts/migrate.ts 默认严格锁定 DB_NAME=heji_dev；建议生产亦将库名配置为 heji_dev，
# 如确需其他库名，请在首次空库建表后同步计算 SHA-256 并写入 schema_migrations，再核对校验和。
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm \
  -e HEJI_ALLOW_MIGRATION=yes api \
  node database/scripts/migrate.ts --apply
```

> 说明：如生产环境需启用 003 增量汇总与 004 结算窗口迁移，请先执行 `--plan` 核对校验和，再按各迁移脚本门禁显式指定目标库与维护参数。

### 4.2 构建并启动全部服务

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
```

### 4.3 定时清理过期非财务记录（Cron）

先以只读 `--plan` 核对预计清理行数，再加入宿主机 `crontab -e`（每日凌晨 03:20 分批清理，不触碰财务事实表）：

```bash
# 只读核对
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T api \
  node database/scripts/cleanup-expired.ts --plan

# 每日定时清理（crontab 示例，需显式设置 HEJI_ALLOW_CLEANUP=yes）
20 3 * * * cd /srv/heji && docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T -e HEJI_ALLOW_CLEANUP=yes api node database/scripts/cleanup-expired.ts --apply >> /var/log/heji-cleanup.log 2>&1
```

### 4.4 MySQL 一致性逻辑备份

使用 `pipefail` + `umask 077` + 临时文件原子重命名 + `--no-tablespaces` 一致性快照导出，避免凭据经 `-p` 参数暴露或失败产生空文件（建议定期做独立恢复演练）：

```bash
bash -c '
  set -euo pipefail
  umask 077
  install -d -m 700 /var/backups/heji
  out="/var/backups/heji/heji-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
  tmp="${out}.tmp"
  trap "rm -f \"$tmp\"" EXIT
  docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T mysql \
    sh -c '\''MYSQL_PWD="$MYSQL_PASSWORD" mysqldump -u"$MYSQL_USER" --single-transaction --no-tablespaces --routines --triggers --set-gtid-purged=OFF "$MYSQL_DATABASE"'\'' \
    | gzip > "$tmp"
  test -s "$tmp"
  mv "$tmp" "$out"
'
```
