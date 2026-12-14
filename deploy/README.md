# 合记（Heji）生产部署与 Nginx 运维说明

本目录同时保留本机回环验收配置（`heji-dev.conf`、`heji-local-https.conf`，勿删改）与公网 Docker/HTTPS 模板（`heji-prod.conf.template`、`security-headers.conf`）。

## 1. Nginx 生产模板说明

- **TLS 与跳转**：80 端口仅放行 `/.well-known/acme-challenge/`（Let's Encrypt HTTP-01 校验），其余请求全部 `308` 跳转 HTTPS；443 启用 `http2` 与 `TLSv1.2 TLSv1.3`。
- **WebSocket 与入口限流**：`/ws` 显式透传 `Upgrade` / `Connection` 与 1 小时读超时；`/api/v1/auth/login`、`/api/v1/auth/register`、`/api/v1/invitations/preview`、`/api/v1/auth/demo` 配置独立 `limit_req_zone`，超限统一返回 JSON `429 RATE_LIMITED`。
- **安全响应头（防覆盖）**：`security-headers.conf` 提供 `Strict-Transport-Security`、`Content-Security-Policy`（`default-src 'self'`、禁用 `unsafe-eval`、允许本地 SVG 与 `wss:`）、`Referrer-Policy: no-referrer`（防 `/join#<token>` 外泄）、`X-Frame-Options: DENY`、`X-Content-Type-Options: nosniff`、`Permissions-Policy`，并在所有声明 `Cache-Control` 的子 `location` 重复 `include`。
- **日志脱敏**：`log_format heji_json` 不记录 `$http_cookie`、`$http_referer` 或带查询串的 `$request_uri`。

## 2. 校验 Nginx 语法（`nginx -t`）

在已安装 Nginx（或容器内）的 Linux 主机上，先用 `envsubst` 渲染模板再执行语法校验：

```bash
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
