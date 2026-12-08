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

### T16 — 建立纸面样式与账本入口

- **前置**为 T15 完成。
- **范围**包括 A/B 变量、纸面边线、金额和无障碍基础样式，以及账本网格的新建卡。
- **文件白名单**为 `apps/web/src/appearance.css`、`apps/web/src/views/BooksView.vue`、`tests/web/invitation-join-ui.py`、`tests/web/ui-polish-ux-ui.py`。
- **Done When** 要求 A/B 样式符合对照表，切换中草稿和当前界面状态保留。空账本和有账本时均可找到新建表单和加入入口，新建卡位于网格末尾且同排等高。邀请流程、触控、键盘焦点和减少动效检查通过。

### T17 — 结算双栏联单

- **前置**为 T16 完成。
- **范围**包括结算双栏、确认前后对比、待确认列表与已确认流水的排版和状态提示。
- **文件白名单**为 `apps/web/src/components/SettlementPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When** 要求 T14 布局断言通过，列表选择器互不串位。隔离验证建议预填零提交、未确认转账不影响余额、确认前后对比、勾选门禁、30 秒锁窗和 `PREVIEW_STALE` 恢复路径。

### T18 — 明细分类与分页月分组

- **前置**为 T17 完成。
- **范围**包括分类色点、按月分组和分页小计状态，延续现有筛选、快速录入及明细操作。
- **文件白名单**为 `apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`tests/web/expense-quick-entry-ui.py`。
- **Done When** 要求同月跨页连续归组，有 `nextCursor` 时末月无残缺小计，其余月份显示已加载笔数和小计。隔离验证作废删除线、冻结、归档只读、正常分页和失败重试，快速录入回归通过。

### T19 — 统计可视化与终验

- **前置**为 T18 完成。
- **范围**包括成员正向双条、分类 Donut SVG 和四项里程碑的端到端隔离验收。
- **文件白名单**为 `apps/web/src/components/ReportPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When** 要求垫付和承担共用起点与比例尺，在零额和大额数据下保持准确且可读。Donut 与明细及 `.category-bar-fill` 同时存在，大额总额完整留在标题区。全部共用验收通过，并记录 A/B 桌面和手机视觉复核。

## 共用验收

每项在 A/B × 1440px、360px、390px 验证本项涉及的正常、空、错误状态，覆盖长文本、大额完整显示、键盘焦点、触控高度、减少动效和 R8。每项运行 `npm test`、`npm run typecheck`、`npm run build` 和以下四套既有隔离浏览器回归。使用 `python -X utf8 <脚本路径> --origin <隔离 Vite 地址>` 并记录实际结果。

- `tests/web/ui-polish-ux-ui.py`
- `tests/web/mobile-book-navigation-ui.py`
- `tests/web/expense-quick-entry-ui.py`
- `tests/web/invitation-join-ui.py`

浏览器回归拦截 API 和 WebSocket，禁止真实 API 或数据库连接与写入。`tests/m4/m4-preview-stale-ui.py` 仅作只读核对，其关键行为在隔离脚本覆盖。验收记录列出实际命令、结果和任何未覆盖项。
