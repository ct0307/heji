# 手账风 UI 全面重构方案（路线 2）

T20–T24 基于已完成的 T19 串行实施，每轮执行一项。本方案正式替代原 A/B 双形态布局与后台口吻文案，保留全部既有 P1 财务、授权、锁窗、邀请、分页与幂等语义。 [项目实现契约](../SPEC.md) · [任务队列](../TASKS.md#手账风-ui-全面重构路线-2)

## 核心目标

彻底消除原界面“B 端财务后台 / Admin 面板”观感，重塑为**「温暖轻盈的生活手账风」**消费级产品：用「暖纸画布 + 纯白大圆角浮卡 + 极浅暖色弥散阴影」替代冷灰底与 1px 细灰框，全站统一为单骨架吸顶顶栏 + `960px` 居中手账画布，并把核心记账交互升级为极速弹窗/Bottom Sheet 与右侧详情抽屉。

## 不可妥协红线

1. **零新依赖**：继续使用 Vue 3、TypeScript、Vite 与原生 CSS Variables，不引入 React、Tailwind、图表库或第三方图标库。全站图标通过零依赖轻量 Vue SVG 组件 `<AppIcon>` 实现，统一 `viewBox="0 0 24 24"`、`fill="none"`、`stroke="currentColor"`、`stroke-width="1.8"`、`stroke-linecap="round"`、`stroke-linejoin="round"`。
2. **零后端改动**：不假设后端新增字段或修改接口。
   - `GET /api/v1/books` 返回 `BookDto[]`（仅含 `id`、`name`、`createdByUserId`、`isArchived`、`financialVersion`），首页账本卡仅展示真实字段与确定性本地封面（支持 `localStorage` 自定义），严禁伪造统计数据。
   - `GET /api/v1/books/:id/expenses` 仅支持 `category`、`from`、`to`、`cursor`；不添加分页下会漏数据的假付款人筛选，继续在存在 `nextCursor` 时隐藏末月残缺小计。
3. **完整保留 P1 财务、协作与安全状态机**：
   - 金额继续使用 BigInt 整数分、`parseYuan`、`splitEqual`、`shareYuan`、`money`、`moneyParts`，HTTP 保持十进制字符串；均分尾差按固定成员 ID 排序。
   - 结算确认保留完整链路：预览核对 → 前后余额对比 → 勾选门禁 → **30 秒短时结算锁窗倒计时** → `PREVIEW_STALE` 自动重拉 → 拒绝/取消/冲正；结清建议仅预填草稿不自动提交。
   - 邀请保持一次性、24 小时有效、同源 `/join#<token>`；首页保留同源链接校验与按账号隔离的内存草稿；成员页保留复制、`navigator.share` 能力检测降级、本地 `uqr` SVG 二维码、回环提示与撤销。
   - 明细编辑保留 `frozen`（已退出成员冻结态）、非录入人只读、412 冲突保留草稿并读取最新版本、历史版本查看、作废原因与历史保留、归档只读及 `Idempotency-Key` / `If-Match` 意图复用。
4. **同步状态、日期控件与移动端无障碍**：
   - 同步状态仅在 `live` 时收纳为顶栏胶囊 `● 已同步`（点击刷新，Hover/Focus 提示“正在接收账本更新 · 每30秒自动核对”）；`connecting` / `offline` / `stopped` 必须直接显示可见文字状态并保留 `role="status"`。
   - 日期选择采用手账胶囊外观 + 原生 `<input type="date">` / `showPicker()`，隐藏粗糙原生 `yyyy/mm/日` 占位符同时保持无障碍与移动端兼容。
   - 桌面端展示 5 个平级胶囊 Tab（`总览` / `开销明细` / `结算与确认` / `统计分析` / `成员与记录`），KPI 主卡移入 `总览` 内部消除切 Tab 跳动；`<= 700px` 手机端采用底部固定 5 槽导航（`总览` / `明细` / 居中突出 `+ 记一笔` / `结算` / `更多→统计与成员`），归档账本 4 槽，并为页面底部预留充足 `padding-bottom`（含 `env(safe-area-inset-bottom)`）防遮挡。
   - 触控高度 `>= 44px`，键盘焦点清晰，`prefers-reduced-motion: reduce` 下关闭非必要过渡与动画，360px / 390px / 1440px 零横向溢出。

## Design Tokens（三套手账纸张主题）

沿用 `heji.interface` 持久化键，扩展 `Appearance = 'a' | 'b' | 'c'`，非法值回退 `'a'`。

| Token | `a` 暖纸苔绿（默认） | `b` 晨雾墨蓝 | `c` 暖杏陶土 | 用途 |
| :--- | :--- | :--- | :--- | :--- |
| `--bg-canvas` | `#FAF8F4` | `#F6F8FB` | `#FBF7F2` | 页面纸张底色 |
| `--bg-surface` | `#FFFFFF` | `#FFFFFF` | `#FFFFFF` | 卡片纯白表面 |
| `--bg-subtle` | `#F3F0E9` | `#EEF2F7` | `#F4EDE5` | 输入框、胶囊槽、悬浮底色 |
| `--bg-accent-soft` | `#E8F3EE` | `#EBF1F8` | `#F9ECE6` | 强调标签底色、Chip 选中微底 |
| `--brand-primary` | `#245947` | `#2E4A6B` | `#B85A3A` | 主按钮、主视觉卡、强调态 |
| `--brand-hover` | `#1C4738` | `#233A54` | `#9E4B2F` | 主按钮 Hover |
| `--text-primary` | `#23221F` | `#1E242B` | `#28221E` | 主标题、核心金额 |
| `--text-secondary` | `#6F6D66` | `#64707D` | `#756A62` | 辅助说明、次级文字 |
| `--text-muted` | `#A3A097` | `#9AA4B0` | `#ABA097` | 时间戳、占位符、弱提示 |
| `--border-hairline` | `rgba(45,40,30,0.06)` | `rgba(30,45,65,0.07)` | `rgba(60,40,25,0.07)` | 极细柔边 |

### 跨主题通用语义色、分类粉彩色与头像色板

- **财务状态色**：应收/已结清 `#1E7A53` / `#E6F5EE`；应付/待确认 `#C75830` / `#FCEEE8`。
- **消费分类粉彩色**：餐饮 `#FFF0E3` / `#D96B27`；交通 `#EBF3FF` / `#3672D9`；住宿与合租 `#F3ECFF` / `#784CE0`；其他 `#EFF2EE` / `#5A6B60`。
- **成员头像 6 组莫兰迪色板**（按用户名 FNV-1a 确定性分配）：
  `(#E3F2EC / #1F6E50)`、`(#FCEEE6 / #C2592B)`、`(#EBF2FC / #2E64B5)`、`(#F4ECFA / #7347C7)`、`(#FDF4DE / #A87616)`、`(#FBEBF0 / #B84266)`。
- **圆角 / 阴影 / 聚焦环 / 数字**：大卡 `20px`、弹窗 `24px`、输入框/分段槽 `14px`、按钮与胶囊 `9999px`；暖色弥散阴影 `--shadow-card` / `--shadow-card-hover` / `--shadow-modal`；聚焦环 `border-color: var(--brand-primary); box-shadow: 0 0 0 3px color-mix(in srgb, var(--brand-primary) 16%, transparent);`；金额强制 `font-variant-numeric: tabular-nums; letter-spacing: -0.02em;`。

## 去后台化文案对照

| 原文案 | 新文案 |
| :--- | :--- |
| 正在接收账本更新 · 每30秒自动核对 | 顶栏胶囊 `● 已同步`（Hover/Focus 提示自动核对说明；离线/停止直接外露状态文字） |
| 刷新账本 / 刷新登记 | 合并入同步胶囊点击刷新，或极简刷新图标按钮 |
| 各卡片顶部的灰色小眉标 | 全部移除，仅保留主标题 |
| 待确认登记 | 待确认收款 |
| 登记我已转出的款项 / 提交转账登记 | 记一笔已转款 / 确认已转出 |
| 录入人：{用户名} | 由 {用户名} 记下 |
| 当前净余额已平。没有需要结清的金额。 | 账目已平，大家谁也不欠谁啦 |
| 没有待确认的转账或冲正请求。 | 暂无待确认的收款或冲正 |
| 可以这样结清 | 推荐这样结清 |
| 垫付与承担，分别查看 | 谁垫付、谁分摊 |

## 串行里程碑（T20–T24）

1. **T20（Phase 1）— 视觉底座、三套手账主题与公共原子组件**：落地 3 套暖纸 CSS Variables、`appearance.ts`（`'a'|'b'|'c'`）、`ui-visuals.ts`（莫兰迪头像色 + 账本封面本地覆盖）、`components/ui/*`（`AppIcon`、`AmountText`、`CategoryBadge`、`MemberAvatar`、`AvatarStack`、`LedgerCoverIcon`、`EmptyState`、`UiModal`、`UiDrawer`）、升级 `AppearanceSettings.vue` 三卡片预览与对应单测；T20 阶段保留旧布局选择器兼容，确保现有 4 套隔离回归零破坏。
2. **T21（Phase 2）— 单骨架吸顶顶栏、五平级 Tab、手机五槽底栏与首页手账封面墙**：移除左侧侧边栏，落地吸顶顶栏（账本快速切换 + 4 态同步胶囊 + 主题按钮 + 用户菜单）与 `960px` 画布；`BookView` 升级为 5 平级胶囊 Tab 与 `<= 700px` 底部 5 槽导航（预留底部安全区），KPI 移入总览；重构 `BooksView` 手账封面墙、虚线 `+ 新建一本账` 弹窗与手账风加入弹窗；同步更新导航与邀请回归。
3. **T22（Phase 3）— 「记一笔」极速弹窗、右侧详情抽屉与总览 Bento 布局**：实现 `ExpenseModal`（新建极速弹窗/Bottom Sheet、Dirty Check、Chip 点选、实时分摊校验、日期胶囊）与 `ExpenseDrawer`（详情/编辑/412 冲突/冻结/作废/历史）；重构 `OverviewPanel` 与 `ExpensePanel`；同步更新快速记账回归。
4. **T23（Phase 4A）— 结算流向卡片、暖色统计看板与成员时间轴页**：重构 `SettlementPanel`（保留 30 秒锁窗/预览/勾选/`PREVIEW_STALE`/冲正）、`ReportPanel`（去重复「查看全部日期」、统一粉彩环形图与双色成员条）与 `MembersPanel`（保留复制/分享/二维码/撤销/改名/归档/退出 + 时间轴）；同步更新抛光回归。
5. **T24（Phase 4B）— 全站去后台化文案核对、旧 CSS 收敛与三主题实机终验**：全面核对文案对照表与无障碍属性，收敛清理废弃旧样式，在 3 套主题 × 1440/390/360px 完成实机视觉终验与 4 套隔离回归全绿收尾。

## 共用验收标准

每项任务均须执行 `npm test`、`npm run typecheck`、`npm run build`，并在独立临时 Vite 端口运行 4 套隔离回归（`ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`），无真实 API 或数据库写入，并经独立只读 Codex Reviewer 审查零 P0/P1。
