# 当前任务队列

本队列把现有专项方案拆成单次可交付的小任务。每轮只让 Writer 执行一个 T 编号；先读对应专项方案，再按 `Done When` 验收。建议每项控制在 15–30 分钟；若发现范围明显超出，应先拆分并更新本文件。状态不代表功能已实现。

状态：`待执行`、`进行中`、`待审查`、`完成`、`阻塞`。

## 快速记账

详细设计：[`development/expense-entry-ux-plan.md`](development/expense-entry-ux-plan.md)

### T1 — 建立快速录入隔离 UI 回归

- 状态：待执行
- 前置：确认测试复用现有隔离浏览器模式，不连接真实 API、WebSocket 或 MySQL。
- 范围：新增快速录入 UI 回归的最小测试入口，覆盖新建表单默认值和提交数据。
- Done When：测试可独立运行；对尚未实现的快速表单行为能明确失败；证据不包含凭据或邀请 token。

### T2 — 展示新建支出的常用字段

- 状态：待执行
- 前置：T1 完成。
- 范围：新建表单常用区展示金额、用途、付款人和当前分摊摘要；不改编辑路径。
- Done When：常用输入和现有预览/保存链路接通；原有编辑、作废和冻结操作保持原行为；相关回归通过。

### T3 — 加入可展开选项和分摊明细

- 状态：待执行
- 前置：T2 完成。
- 范围：日期、分类、成员和分摊方式的按需编辑，以及逐成员预览。
- Done When：展开/收起不重置输入；金额明细来自现有 preview；指定金额不平衡时仍禁止保存；键盘操作可用。

### T4 — 验证草稿保留和编辑旧支出

- 状态：待执行
- 前置：T3 完成。
- 范围：成功、服务端错误、412 冲突，以及编辑旧支出的既有流程。
- Done When：失败保留草稿、成功关闭表单；编辑、作废和冻结路径保持不变；专项隔离回归通过。

### T5 — 验证快速记账响应式布局和项目构建

- 状态：待执行
- 前置：T4 完成。
- 范围：A/B 桌面和 360px/390px 手机布局，以及本专项的最终验证。
- Done When：正常、空、错误和冲突状态无横向溢出或遮挡；`npm test`、`npm run typecheck`、`npm run build` 和专项浏览器回归通过；未做真实数据库写入。

## 邀请与加入账本

详细设计：[`development/invitation-join-ux-plan.md`](development/invitation-join-ux-plan.md)

### T6 — 实现邀请链接纯解析和单元测试

- 状态：待执行
- 范围：新增同源 `/join#<token>` 链接解析函数及 Node 内置测试。
- Done When：合法链接提取 token；外站、错误路径、query、空 hash、错误长度和非法字符均拒绝；无效输入不触发请求且测试通过。

### T7 — 增加账本页加入入口

- 状态：待执行
- 前置：T6 完成。
- 范围：在账本页增加可键盘操作的加入入口和邀请链接输入，导航复用现有 `/join`。
- Done When：空账本和已有账本均可找到入口；有效链接进入既有预览/确认；无效链接给出反馈且不请求 API；登录恢复流程不变。

### T8 — 增加邀请分享动作

- 状态：待执行
- 前置：确认现有成员邀请界面和复制流程。
- 范围：保留复制/撤销，增加受浏览器能力检测保护的系统分享。
- Done When：不支持系统分享时仍可复制；用户取消分享不会意外复制或消费邀请；token 不进入日志或证据。

### T9 — 评估并实现本地二维码（依赖门禁）

- 状态：阻塞（等待单独依赖许可）
- 前置：先向用户说明包名、npm 来源、用途和安装脚本风险，取得本任务的明确许可并完成审计。
- 范围：在浏览器本地生成与邀请链接相同内容的二维码；不调用外部二维码服务。
- Done When：编码内容与复制链接一致；回环地址明确标记仅本机可用；无外部请求；未获许可时保持阻塞，不安装依赖。

### T10 — 完成邀请流程隔离浏览器验收

- 状态：待执行
- 前置：T6–T8 完成；T9 若未获依赖许可则明确标为未实现，不阻塞其余验收。
- 范围：无效/过期/撤销/已使用邀请，明确确认、复制/分享、空状态和 A/B 桌面/手机布局。
- Done When：隔离回归及项目测试、类型检查、构建通过；无真实 API、数据库、账号或邀请写入；验收记录不含 token。

## 手机导航与余额区域

### T11 — 对齐手机快捷导航与余额区域显隐

- 状态：完成
- 设计：[`superpowers/specs/2026-12-01-mobile-book-navigation-design.md`](superpowers/specs/2026-12-01-mobile-book-navigation-design.md)。用户已确认设计并允许续接现有未提交 UI 改动。
- 范围：A/B 手机样式统一五槽导航；归档账本四槽；更多保留统计/成员记录入口；完整余额区域仅总览显示。复用正式记账流程、现有路由和服务端口径。
- 文件范围：续接现有 `apps/web/src/views/BookView.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/m3.css`；本轮新增差异限定 `apps/web/src/appearance.css`、`tests/web/mobile-book-navigation-ui.py` 与 T11 设计/计划/验证记录。其他工作区文件不纳入。
- Done When：A/B 桌面及 360px/390px 手机隔离回归覆盖导航跳转、当前项、角标、归档、空/错误状态、记账入口与无横向溢出；`npm test`、`npm run typecheck`、`npm run build` 通过；独立只读 Reviewer 无 P0/P1；不连接真实数据库。
- 基线：设计前置提交 `68e46fc` 加本轮开始时已获准的未提交 UI 内容；起始哈希及本轮 UI 回归记录在 `.planning/mobile-book-navigation/`。
- 实施：仅新增 `tests/web/mobile-book-navigation-ui.py`，并对 B 手机断点去除两项显示覆盖与一项零底部留白覆盖；`BookView.vue`、`OverviewPanel.vue` 和 `m3.css` 的既有改动未由本轮修改。
- 验证：隔离浏览器回归（5182）通过；`npm test` 172/172；`npm run typecheck`、`npm run build` 通过；未连接真实 API、WebSocket 或 MySQL。
- Reviewer：首次只读审查提出 P2（缺少明细槽单独跳转断言）；已补该断言并复跑。独立只读复查结论：未发现 P0/P1/P2。基线 `68e46fc` 加起始快照，目标为当前工作区；范围仅为 `appearance.css` 的 T11 增量、新增浏览器回归及 T11 文档，其他既有工作区差异已排除。
- 完成记录：`python -X utf8 tests/web/mobile-book-navigation-ui.py --origin http://127.0.0.1:5182` 通过；`npm test` 172/172；`npm run typecheck` 退出0；`npm run build` 退出0。所有 API/WS 经 MockApi 隔离，无真实数据库连接或写入。

## 每项任务的执行记录

完成任务后由 Writer 更新对应状态和记录：基线提交、改动文件、验证命令及结果、Reviewer 结论、遗留问题。Reviewer 报告 P0/P1 时保持 `待执行` 或 `进行中`，修复后重新审查；只有零 P0/P1 且验收证据齐全时才能标记 `完成`。
