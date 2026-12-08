# 纸面质感 UI 重构方案

T16–T19 基于已完成的 T15 串行实施，每轮执行一项。功能沿用项目实现契约和已有 P1 要求。 [项目实现契约](../SPEC.md) · [任务队列](../TASKS.md#纸面质感-ui-重构)

## 红线（零妥协）

- 零重依赖。使用 Vue 3、TypeScript、Vite 和原生 CSS 变量，禁止引入 UI 库、图表库或外部字体 CDN。
- A/B 通过 `data-interface` 纯 CSS 切换，复用同一 DOM 和组件实例。切换保留当前路由、表单草稿、筛选、分页和确认状态。
- 金额沿用 BigInt 整数分、HTTP 十进制字符串和现有格式化，使用 `tabular-nums` 对齐。360px 和 390px 视口零横向溢出，金额小数零折断。
- 结清建议仅预填草稿，提交需要用户显式操作。仅已确认转账计入余额。保留确认前后对比、勾选门禁、30 秒锁窗与 `PREVIEW_STALE` 过期处理。
- 邀请保持 24 小时有效、一次性、同源。复用本地 SVG 二维码和回环地址提示，禁止向第三方传送邀请链接。
- 作废记录显示删除线及状态文字，冻结态保留原限制，归档账本只读。
- R8 要求用可见文字、图形或线型配合颜色区分状态。触控控件高度 ≥44px，键盘焦点清晰可见，动效遵循 `prefers-reduced-motion` 降级。
- 实现沿用既有 API、权限、财务算法和数据模型。各里程碑的文件白名单限定实现和隔离测试文件，完成记录写入 `docs/TASKS.md`。

## 已锁定兼容决策

1. `BooksView` 在网格末尾放置等高的内联虚线新建卡，保留可见的 `<h2>创建新账本</h2>` 与原表单，兼容 `invitation-join-ui.py`。
2. `SettlementPanel` 双栏采用联单视觉，保留 `.settlement-columns > section` 和 `align-items: start`，兼容 `ui-polish-ux-ui.py` 的 T14 断言。待确认列表与已确认流水使用独立 class，避免 `.transfer-list` 匹配串位。
3. `ExpensePanel` 零后端改动。分类使用 6px 低饱和语义色点并保留分类文字。按已加载数据的账本日期分月，追加分页时合并同月。存在 `nextCursor` 时末月隐藏残缺整月小计，其余月份显示「已加载 N 笔 · 小计」，金额仅按已加载数据和既有财务口径计算。本期不加入局部前端过滤，以免出现假空态。
4. `ReportPanel` 将成员垫付与承担绘为同起点的正向双条，明确标注两项金额，避免用居中 0 轴绘出净差。两者都不等于当前净余额。手写 Donut SVG 与右侧分类明细和 `.category-bar-fill` 共存，窄屏可纵向堆叠。圆心显示分类笔数或精简标签，期间总额完整显示在标题区。图形比例先用 BigInt 计算，再转换为有界绘图值，零总额走空态。

## A/B Design Tokens

| 变量或样式 | A（雾青工作台） | B（墨蓝账页） |
| --- | --- | --- |
| `--page` | `#f2f5f2` | `#f1f3f6` |
| `--surface` | `#fcfdfb` | `#ffffff` |
| `--surface-subtle` | `#eaf0ea` | `#f5f7fa` |
| `--ink` | `#1c2f27` | `#1e2d3d` |
| `--muted` | `#55665d` | `#586776` |
| `--accent` | `#254c3e` | `#354d66` |
| `--accent-dark` | `#1a382d` | `#24384d` |
| `--accent-soft` | `#e4ede6` | `#e7edf3` |
| `--payable` | `#8f4b2c` | `#874830` |
| `--amber` | `#855a1c` | `#7d5620` |
| `--amber-soft` | `#faf4e6` | `#f8f3e8` |
| `--line` | `#dce5dd` | `#d6dee6` |
| `--line-strong` | `#b9c8bc` | `#adbacb` |
| `--radius` | `8px` | `3px` |
| 阴影与边线 | 无弥散阴影 | 无投影，`1px solid` 发丝实线、`3px double` 会计双底线、`1px dashed` 票据虚线 |

## 串行里程碑

### T16 — 纸面 Token、A/B 气质分化、金额排版与底栏收编（模块 1）

- **前置**：T15 完成。
- **范围**：A/B Design Tokens 升级与气质分化。B 彻底去弥散投影，圆角 2–4px，采用 1px 发丝实线、3px double 会计双底线和 1px dashed 票据虚线，右侧 280px 摘要栏使用微冷纸灰底，Hero 去大色块并改为顶部极细强调线。A 将卡片弥散阴影改为明度差与留白倍率，并弱化左侧栏厚重感。精细金额排版为 Hero 主金额 `¥` 缩至 0.56em、微抬并降透明度，`.xx` 缩至 0.68em、约 0.72 透明且保留两位小数与 `tabular-nums`；列表金额整数与小数严格同字号同基线、仅降低小数透明度至约 0.62，零空白换行以兼容单行 Range 检测与精确文本断言。主按钮增加顶部内高光与按压微下沉，时长 150ms、曲线 `cubic-bezier(0.16, 1, 0.3, 1)`；提供高对比兼容焦点环（`outline: 2px solid transparent` + `box-shadow`），`prefers-reduced-motion` 下动效全归零。将 `m3.css` 手机底栏硬编码蓝色收编为 A/B 主题变量，并同步更新 `AppearanceSettings.vue` 的 A/B 预览缩略图配色与纸面语言。
- **文件白名单**：`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`apps/web/src/components/AppearanceSettings.vue`、`apps/web/src/views/BookView.vue`、`apps/web/src/finance.ts`。
- **Done When**：A/B 纯 CSS 切换不丢态；Hero 与列表金额无折断、无空格偏差；`m3.css` 手机底栏无旧蓝残留；`npm test`、`npm run typecheck`、`npm run build` 及四套隔离回归全部通过。

### T17 — 公共入口样张、实体书脊账本卡与手机顶栏瘦身（模块 2）

- **前置**：T16 完成。
- **范围**：`AuthView.vue` 左侧升级为“核心主张 + 纯 HTML/CSS 静态微型示例对账票据”，明确标为示例票据，金额等宽并显示已核对标记，`<=700px` 自动隐藏以保留首屏登录框。`BooksView.vue` 取消单字灰底方块，改为左侧 4–5px、按账本 ID 稳定映射的低饱和书脊色条和 1px dashed 底部操作分隔；废除底部通栏大白卡，改为卡片网格末尾等高内联虚线新建卡，保留可见 `<h2>创建新账本</h2>` 与原表单，零破坏 `invitation-join-ui.py`。`App.vue` 与 `appearance.css` 在 `<=700px` 且进入 `/books/:id` 时收紧重复顶栏，保留 `.book-utility-bar` 位于 `.book-heading` 之上，并保留完整文字 `role="status"` 同步态以释放首屏空间。
- **文件白名单**：`apps/web/src/views/AuthView.vue`、`apps/web/src/views/BooksView.vue`、`apps/web/src/App.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：A/B × 1440/360/390px 下 `/login`、`/books`、`/books/:id` 无溢出；新建卡及既有邀请、导航、页头断言全通过；四套隔离回归及项目构建全绿。

### T18 — 结算页行动阶梯、30 秒锁窗进度条与 Toast/Banner 分层（模块 3）

- **前置**：T17 完成。
- **范围**：`SettlementPanel.vue` 建立三层行动阶梯。第 1 层待自己核对强强调，采用左侧 3px 实色边与主按钮，待对方核对明显降权但保留文字状态；第 2 层双栏联单视觉衔接，保留 `.settlement-columns > section` 与 `align-items: start` 兼容 T14，预填金额聚焦并叠加 1.1s 柔和浅底色淡出高亮动画，`prefers-reduced-motion` 下静默跳过；第 3 层收紧顶部净余额为紧凑水平条，底部已确认转账改为独立 `.confirmed-transfer-list` 归档流水样式，避免与待确认 `.transfer-list` 串位。删减多余眉标，改为标题右侧 12px 弱化副注。30 秒锁窗条带改为温和琥珀浅底、等宽倒计时和由响应式 `remaining / 30` 驱动的细进度条，不使用写死 30s 的 CSS 关键帧。实现轻量悬浮 Toast，保留 `role="status"`、驻留 ≥4s、悬停/聚焦不消失且不顶跳页面，承接已填入建议金额、已复制/分享邀请、开销保存/作废等瞬时反馈；持久/风险提示统一为 `1px` 细框与左侧 `3px` 语义色条的 Inline Banner。
- **文件白名单**：`apps/web/src/toast.ts`（新增轻量状态）、`apps/web/src/App.vue`、`apps/web/src/components/SettlementPanel.vue`、`apps/web/src/components/MembersPanel.vue`、`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：T14 全部断言、锁窗/预览/`PREVIEW_STALE`、Toast `role="status"` 与 A/B 窄屏无遮挡均通过；四套隔离回归及项目构建全绿。

### T19 — 明细色点与分页月分组、零依赖手写 SVG 统计与终验（模块 4）

- **前置**：T18 完成。
- **范围**：`ExpensePanel.vue` 去掉满屏灰胶囊，改为固定消费分类 6px 低饱和语义色点并紧邻文字标签；增加银行账单式安全按月分组头（`YYYY年MM月`），保证 `.expense-rows > li` 仍精确对应每笔开销行。有 `nextCursor` 时末月隐藏残缺小计，其余月份标注「已加载 N 笔 · BigInt 精确小计」；保留作废删除线、冻结态与归档只读。`ReportPanel.vue` 新增纯 Vue + 原生 `<svg>` 分类构成极细环形图 Donut，与右侧分类明细及 `.category-bar-fill` 共存，圆心展示分类笔数或精简标签，超大期间总额留在标题区且不溢出。成员垫付 vs 承担改为同起点双条正向对比，不做居中 0 轴净差并严守财务口径。覆盖零消费、单分类、极端大额及 360/390px 窄屏上下堆叠降级。
- **文件白名单**：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/ReportPanel.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：四套隔离回归、项目测试/类型检查/构建 100% 通过，并完成内置浏览器 A/B × 桌面/手机真实视觉终验。

## 共用验收

每项在 A/B × 1440px、360px、390px 验证本项涉及的正常、空、错误状态，覆盖长文本、大额完整显示、键盘焦点、触控高度、减少动效和 R8。每项运行 `npm test`、`npm run typecheck`、`npm run build` 和以下四套既有隔离浏览器回归。使用 `python -X utf8 <脚本路径> --origin <隔离 Vite 地址>` 并记录实际结果。

- `tests/web/ui-polish-ux-ui.py`
- `tests/web/mobile-book-navigation-ui.py`
- `tests/web/expense-quick-entry-ui.py`
- `tests/web/invitation-join-ui.py`

浏览器回归拦截 API 和 WebSocket，禁止真实 API 或数据库连接与写入。`tests/m4/m4-preview-stale-ui.py` 仅作只读核对，其关键行为在隔离脚本覆盖。验收记录列出实际命令、结果和任何未覆盖项。
