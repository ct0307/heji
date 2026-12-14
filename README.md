# 合记（Heji）

多人共享账本与确定性费用分摊全栈系统——前端采用 Vue 3 + TypeScript + Vite，后端采用 Express 5 + WebSocket + MySQL 8，核心财务引擎零浮点运算、全链路 `BigInt` 整数分记账并经真实数据库、并发锁窗、660 万行恢复对账及 7 套隔离 Playwright 回归验证。

> 核心特性：**44 个 OpenAPI 3.1 契约端点** · **4 套自研主题与 PWA 移动端适配** · **单机 Docker Compose + Nginx TLS/WSS 生产编排** · **GitHub Actions CI 自动化门禁**

---

## 核心财务与一致性约束

1. **零浮点财务计算**：领域层与存储层全部使用 `BigInt` 整数分；HTTP / OpenAPI 契约统一传输十进制字符串（如 `"100.01"`）。
2. **确定性尾差分配**：均分（`splitEqual`）、按份数/权重（`splitByWeights`）与按百分比（`splitByPercentages`）统一采用最大余数法，平局按固定成员 ID 字典序分配，与输入顺序无关。
3. **建议不是付款，余额恒守恒**：结清建议仅作草稿辅助；只有经对方确认的转账才变更账本余额，且全账本任意时刻满足净余额之和为 `0`、`Σ垫付 = Σ承担`、`Σ转出 = Σ转入`。
4. **不可变审计与双边冲正**：支出保留历史版本（`expense_versions`），编辑强校验 `If-Match` 强 ETag；已确认转账不可篡改，仅允许通过双方确认独立反向冲正（`REVERSAL`）抵消，且转账与冲正不计入消费统计。
5. **服务端唯一授权与隐私保护**：所有权限、配额、限流、状态机锁窗均由服务端事务裁决；会话采用 `HttpOnly` + `SameSite=Lax`（生产 `__Host-heji_sid` + `Secure`）+ CSRF Token + `Origin` 精确匹配；访问/错误日志严格脱敏且 `Referrer-Policy: no-referrer` 防邀请链接泄漏。

---

## 系统架构

```mermaid
flowchart LR
  User["桌面 / 手机 PWA 浏览器\n(Vue 3 · 4 主题 · visualViewport · A4 打印)"]
  Nginx["Nginx 1.27\n(TLS 1.2/1.3 · HTTP->HTTPS 308\n/ws 升级 · 入口限流 JSON 429 · HSTS/CSP)"]
  API["Node 24 + Express 5 + ws\n(/healthz & /readyz 摘流 · JSON 脱敏日志\nCIDR 可信代理 · 配额/熔断 · 30s 结算锁窗)"]
  Domain["@heji/domain\n(纯 BigInt 分摊 · 余额与最小化结清建议)"]
  MySQL[("MySQL 8.4\n(001/002 基础库 · 003 增量汇总\n004 结算锁窗 · 批清理脚本)")]

  User -->|HTTPS / WSS| Nginx
  Nginx -->|HTTP /api/* & /ws| API
  API --> Domain
  API -->|FOR UPDATE 事务| MySQL
```

---

## 四大核心工程实践

| 工程专题 | 问题背景与关键设计 | 已验证证据 |
| --- | --- | --- |
| **1. `003` 增量汇总表与冷热分离** | 长账本每次实时全量聚合导致读取变慢；通过 [003 迁移](database/migrations/003_m4_incremental_summaries.sql) 与 [mysql-summaries.ts](apps/api/src/modules/finance/mysql-summaries.ts) 在同一财务事务内维护 `finance_member_totals`、`finance_daily_members`、`finance_daily_categories` 增量派生汇总 | 12 组并发读/写基准测试 P95 均达本机 500ms / 800ms 目标且 0 系统故障；对比回表全量审计 4,802,850 行结构恢复（807.15 秒）核对一致，详见 [defense-evidence.md](docs/development/defense-evidence.md) |
| **2. `004` 30 秒短时结算锁窗状态机** | 确认收款同时被其他成员改账会引发预览失真；[004 迁移](database/migrations/004_settlement_windows.sql) 与 [settlement-window.ts](apps/api/src/shared/settlement-window.ts) 在事务内按「账本 → 成员 → 窗口 → 业务对象」`FOR UPDATE` 加锁，单调时钟扣除往返，窗口期内旁路写统一 `409 SETTLEMENT_WINDOW_ACTIVE` 拦截 | 窗口期冲突、主动关闭冷却、前后端倒计时扣往返及原子绑定确认测试全绿，详见 [m4-settlement-window.test.ts](tests/integration/m4-settlement-window.test.ts) |
| **3. 20 表 / 660 万行恢复与全表核验** | 大规模历史账本恢复易漏外键或派生汇总不一致；结合一致性备份与固定 v2 恢复验证脚本逐表核验迁移校验和、外键、历史分摊与派生余额 | 独立恢复目标 `heji_m4_restore_004_timed` 完成 **20 表 / 6,609,958 行** 单次恢复耗时 **8 分 23.96 秒**（满足 30 分钟目标），全量摘要与余额守恒全部通过，见 [m4-restore-timed-real-verification.md](docs/development/m4-restore-timed-real-verification.md) |
| **4. `/ws` 实时失效 + `If-Match 412` 草稿保留** | 修复 `ExpenseDrawer.vue` 监听同 ID 新账本对象替换时静默重拉覆盖用户草稿的并发缺陷；协同真库双标签页实时通知后保留本地未提交输入，旧 ETag 触发 `412 ETAG_MISMATCH` 后支持保留草稿读取最新版本再提交 | 已通过 [real-e2e-ui3.py](tests/web/real-e2e-ui3.py) 真库双浏览器协同实测（含 `/ws BOOK_CHANGED` 帧与 `If-Match` 请求头前后变化核验） |

---

## 体验与生产能力清单

- **四套响应式主题与移动端/PWA 优化**：`墨绿账簿`、`云白`、`晴日橙`、`曜石黑` 实时切换并同步 `<meta name="theme-color">`；支持 `manifest.webmanifest` 与图标；手机端 `<=700px` 输入框 `>=16px` 防自动放大；`visualViewport` 区分软键盘弹出与双指缩放（`scale > 1.05` 不误藏底栏）。
- **多种分摊与对账归档**：支持均分、指定金额、**按份数（支持 3 位小数权重）与按百分比（严格 100.00%）**，保存统一固化为 `EXACT`；支出列表支持 **UTF-8 BOM + RFC 4180 + 防公式注入（`+ - = @ \t \r \n` 含前导空白）CSV 导出**与分页截断提示；统计报表支持 **A4 `@media print` 对账单**（强绑定报表与 `snapshot.financialVersion` 一致性，展示全账本 `BigInt` 净余额守恒核对行）。
- **账号自助与隔离演示沙盒**：支持 `PATCH /api/v1/auth/me` 实时同步成员昵称，以及 `POST /api/v1/auth/password` 原密码校验后**同事务吊销全部其他会话、踢断旧 `/ws` 并轮换 Cookie/CSRF**；可选 `DEMO_MODE_ENABLED=true` 开启登录页「一键体验演示账本」（`@demo.heji.invalid` 保留域隔离沙盒，跨区邀请 403 阻断）。
- **运维底座与 CI**：支持 `/healthz` & `/readyz` 探针、`SIGTERM` 摘流优雅停机、结构化脱敏 JSON 日志、`HOST` + CIDR/跳数可信代理与配额熔断、过期非财务表限流分批清理脚本（[cleanup-expired.ts](database/scripts/cleanup-expired.ts)，须 `HEJI_ALLOW_CLEANUP=yes`）、多阶段非 root [Dockerfile](Dockerfile) 与 [docker-compose.prod.yml](docker-compose.prod.yml)、以及 [GitHub Actions CI](.github/workflows/ci.yml)。

---

## 快速开始

### 1. 本地开发启动（Node 24.14+ & MySQL 8）

```powershell
# 安装依赖（禁用安装脚本并执行审计）
npm ci --ignore-scripts
npm audit

# 复制本地环境变量并填写 MySQL 连接信息（默认库名 heji_dev）
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

# 只读检查迁移计划，获确认后再执行受控迁移
npm run db:plan
if ($LASTEXITCODE -ne 0) { throw '基础迁移计划检查失败' }
npm run db:summary:plan
if ($LASTEXITCODE -ne 0) { throw '汇总迁移计划检查失败' }
npm run db:window:plan
if ($LASTEXITCODE -ne 0) { throw '结算窗口迁移计划检查失败' }
```

仅在首次空库初始化或经确认的变更时执行迁移，须事先获得明确授权。下例为首次空库全流程，已有库仅执行获批的待应用步骤。**MySQL DDL 会隐式提交，中途失败严禁直接重跑，须先排查迁移表与实际库状态。**

```powershell
try {
    $env:HEJI_ALLOW_MIGRATION='yes'
    npm run db:migrate
    if ($LASTEXITCODE -ne 0) { throw '基础迁移失败' }
    npm run db:summary:migrate -- --apply --database=heji_dev --maintenance
    if ($LASTEXITCODE -ne 0) { throw '汇总迁移失败' }
    npm run db:window:migrate -- --apply --database=heji_dev --maintenance
    if ($LASTEXITCODE -ne 0) { throw '结算窗口迁移失败' }
} finally {
    $env:HEJI_ALLOW_MIGRATION='no'
}
```

```powershell
# 分别启动后端 API (127.0.0.1:3001) 与前端 Vite (127.0.0.1:5174)
npm run dev:api
npm run dev:web
```

> 本地开发启用一键体验演示沙盒时，可在 API 启动环境临时设置 `DEMO_MODE_ENABLED=true`。

### 2. 单机 Docker Compose 生产编排（Linux）

```bash
cp deploy/.env.prod.example .env.prod
chmod 600 .env.prod
# 编辑 .env.prod 填写 APP_DOMAIN、强随机数据库口令及 DEMO_MODE_ENABLED 等参数

docker compose --env-file .env.prod -f docker-compose.prod.yml up -d mysql
# 首次空库迁移、Let's Encrypt 证书签发、定时清理与一致性备份详见 deploy/README.md
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
```

---

## 自动化测试、CI 与已知限制

默认 `npm test` 不依赖数据库。以下真库测试（含端到端脚本）仅在明确授权后执行，保留本轮虚构测试数据，不清库。

**并发验证边界**　本机 12 组常规读写压测的 P95 均达标，分散到不同账本时确认成功 4259/4259。历史同一热点账本连续高频写入时，预览与确认之间发生版本争用，确认成功 **0/3364**，全部返回 `PREVIEW_STALE`。读写延迟达标不能保证争用下确认成功，详见[答辩证据 E-PERF](docs/development/defense-evidence.md)。

| 检查项 | 命令 | 覆盖范围 |
| --- | --- | --- |
| 领域算法与性质测试 | `npm run test:domain` | 金额解析、均分/权重/百分比各 10,000 组随机 `BigInt` 守恒与结算归零 |
| 领域 + HTTP 集成单测 | `npm test` | 245 项离线用例（含探针/摘流/脱敏日志、CIDR/配额/熔断、清理门禁、Nginx/Docker 模板校验、导出防注入、CI 校验） |
| 独立类型检查 | `npm run typecheck` | TypeScript 与 Vue 类型检查 |
| MySQL 真库测试 | `npm run test:db` | MySQL 集成用例 |
| Windows 真库测试 | `npm run test:db:windows` | Windows 下的 MySQL 测试入口 |
| 类型检查与生产构建 | `npm run build` | `tsc --noEmit` + `vue-tsc --noEmit` + Vite 生产打包 |
| OpenAPI 契约核对 | `node docs/api/generate.mjs` | 生成并核对 44 个 HTTP 操作、541 处内部引用（CI 校验零漂移） |
| 隔离浏览器回归（7 套） | `tests/web/*.py`（除 `real-e2e-ui3.py`） | 四主题、响应式 360/390/700/701/1440px、分摊/锁窗/邀请/PWA/CSV/A4 打印全流程 |
| 真库全链路端到端 | `tests/web/real-e2e-ui3.py` | 真实本地 API + MySQL `heji_dev`（保留本轮虚构测试数据，不清库） |

**客观限制与未在本机覆盖项**：
- 当前开发机（Windows）未安装 `nginx` 与 `docker` CLI，因此生产 Nginx 模板的 `nginx -t` 实跑及 `docker compose` 真实容器构建与公网 HTTPS 签发需在目标 Linux 主机按 [deploy/README.md](deploy/README.md) 实测；
- 移动端 PWA/软键盘与 A4 打印排版基于无头 Chromium 模拟验证，物理 iOS Safari 与实体打印机待真机环境确认。

---

## 目录导航

| 目录 / 文件 | 说明 |
| --- | --- |
| [apps/web](apps/web) | Vue 3 前端界面、四主题样式、PWA 清单图标与导出打印模块 |
| [apps/api](apps/api) | Express 5 HTTP API、WebSocket 实时失效、结构化日志、停机摘流与演示沙盒 |
| [packages/domain](packages/domain) | 纯 `BigInt` 分摊与结算领域引擎及性质测试 |
| [packages/contracts](packages/contracts) | 前后端共享 TypeScript 契约与 [OpenAPI 3.1 文档](docs/api/openapi.json) |
| [database](database) | SQL 迁移（001–004）、迁移脚本与过期非财务表限流清理脚本 |
| [deploy](deploy) | Nginx 生产 HTTPS/WSS 模板、安全响应头片段、`.env.prod.example` 与部署手册 |
| [tests](tests) | 领域、HTTP、MySQL 并发、恢复基准与 Playwright 端到端测试集 |
| [.github/workflows/ci.yml](.github/workflows/ci.yml) | GitHub Actions 自动化验证流水线 |
| [docs/SPEC.md](docs/SPEC.md) · [docs/TASKS.md](docs/TASKS.md) | 架构红线契约、任务队列与各阶段审查验收记录 |
