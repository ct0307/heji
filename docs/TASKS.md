# 当前任务队列

本队列把现有专项方案拆成单次可交付的小任务。每轮只让 Writer 执行一个 T 编号；先读对应专项方案，再按 `Done When` 验收。建议每项控制在 15–30 分钟；若发现范围明显超出，应先拆分并更新本文件。状态不代表功能已实现。

状态：`待执行`、`进行中`、`待审查`、`完成`、`阻塞`。

## 快速记账

详细设计：[`development/expense-entry-ux-plan.md`](development/expense-entry-ux-plan.md)

### T1 — 建立快速录入隔离 UI 回归

- 状态：完成
- 前置：确认测试复用现有隔离浏览器模式，不连接真实 API、WebSocket 或 MySQL。
- 范围：新增快速录入 UI 回归的最小测试入口，覆盖新建表单默认值和提交数据。
- Done When：测试可独立运行；对尚未实现的快速表单行为能明确失败；证据不包含凭据或邀请 token。

完成记录：
- 基线：`352513f`
- 改动文件：`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`
- 验证：`python -X utf8 -m py_compile tests/web/expense-quick-entry-ui.py` 与 AST/行尾空白/模拟器脱敏自检通过；本地 Vue 隔离运行（`--origin http://127.0.0.1:5174`）通过默认值、提交请求体、刷新与隔离断言，随后明确失败于 `QUICK_MORE_OPTIONS`（退出码 1，真红灯）；未连接真实 API、WebSocket 或 MySQL，未写入证据文件或修改业务源码。
- Reviewer：独立只读审查（`strict-review`）结论：未发现 P0/P1/P2 问题；基线 `352513f`，范围仅 `tests/web/expense-quick-entry-ui.py`，已排除未跟踪 `.planning/`。

### T2 — 展示新建支出的常用字段

- 状态：完成
- 前置：T1 完成。
- 范围：新建表单常用区展示金额、用途、付款人和当前分摊摘要；不改编辑路径。
- Done When：常用输入和现有预览/保存链路接通；原有编辑、作废和冻结操作保持原行为；相关回归通过。

完成记录：
- 基线：`d4f4015`
- 改动文件：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`
- 验证：`npm test` 172/172 通过；`npm run typecheck` 通过；标准 `npm run build`（61 模块）通过；`python -X utf8 -m py_compile tests/web/expense-quick-entry-ui.py` 通过；本地隔离 Vue（独立端口 `58142`，测后已关闭）运行 `tests/web/expense-quick-entry-ui.py --stage t2` 覆盖 A/B × 1440/360/390px 常用区/动态摘要/保存契约/编辑/历史/作废/冻结/只读全部通过（退出 0）；默认全量运行在 T2 通过后仍于 `QUICK_MORE_OPTIONS` 明确失败（保留 T3 红灯，退出 1）；`tests/web/mobile-book-navigation-ui.py` 通过（退出 0）。所有接口/WS 隔离，未连接真实 API 或 MySQL；截图未做人工视觉复核（留待 T5 终验）。
- Reviewer：独立只读审查（`strict-review`）结论：未发现 P0/P1/P2 问题；基线 `d4f4015`，范围仅 `ExpensePanel.vue`、`appearance.css`、`expense-quick-entry-ui.py`，确认 `<script setup>` 与基线逐字节一致、未提前实现 T3、原 T1/T3 断言完好，已排除未跟踪 `.planning/`。

### T3 — 加入可展开选项和分摊明细

- 状态：完成
- 前置：T2 完成。
- 范围：日期、分类、成员和分摊方式的按需编辑，以及逐成员预览。
- Done When：展开/收起不重置输入；金额明细来自现有 preview；指定金额不平衡时仍禁止保存；键盘操作可用。

完成记录：
- 基线：`a7c4cdb`
- 提交：`5504dff`
- 改动文件：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`
- 验证：`npm.cmd test` 172/172 通过；`npm.cmd run typecheck` 通过；标准 `npm.cmd run build`（61 模块）在宿主环境通过，Codex 沙箱内受 esbuild 权限限制改用 `--configLoader native` 通过；`python -X utf8 -m py_compile tests/web/expense-quick-entry-ui.py` 通过；临时隔离 Vite（`127.0.0.1:58143`，测后已关闭）运行 `tests/web/expense-quick-entry-ui.py`（含 `quick_entry()`、A/B × 1440/360/390px、`Enter`/`Space` 键盘操作、折叠不重置、收起状态 `preview.issue`/差额阻止保存及原编辑/冻结/作废/只读路径）全部通过（退出 0）；`tests/web/mobile-book-navigation-ui.py` 通过（退出 0）；`appearance-ui.py` 与 `appearance-refinement-ui.py` 均实际运行，但在早于 T3 的旧定位器（“新增开销”与新建“备注”）处失败。所有接口/WS 隔离，未连接真实 API 或 MySQL；截图人工视觉复核留待 T5 终验，成功/服务端错误/412 冲突草稿保留专项回归留待 T4。
- Reviewer：独立只读审查（`strict-review`）结论：未发现 P0/P1/P2 问题；基线 `a7c4cdb`，范围仅 `ExpensePanel.vue`、`appearance.css`、`expense-quick-entry-ui.py`，确认 `<script setup>` 与基线一致、未扩展至 T4/T5，已排除未跟踪 `.planning/`。

### T4 — 验证草稿保留和编辑旧支出

- 状态：完成
- 前置：T3 完成。
- 范围：成功、服务端错误、412 冲突，以及编辑旧支出的既有流程。
- Done When：失败保留草稿、成功关闭表单；编辑、作废和冻结路径保持不变；专项隔离回归通过。

完成记录：
- 基线：`777e103`
- 提交：`10c80e6`
- 改动文件：`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`（未修改业务源码）
- 验证：`npm.cmd test` 172/172 通过；`npm.cmd run typecheck` 通过；标准 `npm.cmd run build`（61 模块）在宿主环境通过（Codex 沙箱内受 esbuild 权限限制改用 `--configLoader native` 通过）；`python -X utf8 -m py_compile tests/web/expense-quick-entry-ui.py` 通过；临时隔离 Vite（`127.0.0.1:58144`，测后已关闭）运行 `tests/web/expense-quick-entry-ui.py` 全量通过（退出 0，覆盖两人 `100.01` 元尾差、新建 503 保留草稿与展开/收起态及 `Idempotency-Key` 复用、编辑旧支出 503/412 冲突恢复、作废旧支出 412 冲突恢复、归档账本禁用路径）；`tests/web/mobile-book-navigation-ui.py` 通过（退出 0）。所有接口/WS 隔离，未连接真实 API 或 MySQL；A/B 桌面与 360/390px 终验及人工视觉截图复核留待 T5。
- Reviewer：独立只读审查（`strict-review`）结论：未发现 P0/P1/P2 问题；基线 `777e103`，范围仅 `tests/web/expense-quick-entry-ui.py`，确认原 T1/T2/T3 断言完好、503/412 预期错误白名单 14 项正反例校验通过、未修改业务源码，已排除未跟踪 `.planning/`。

### T5 — 验证快速记账响应式布局和项目构建

- 状态：完成
- 前置：T4 完成。
- 范围：A/B 桌面和 360px/390px 手机布局，以及本专项的最终验证。
- Done When：正常、空、错误和冲突状态无横向溢出或遮挡；`npm test`、`npm run typecheck`、`npm run build` 和专项浏览器回归通过；未做真实数据库写入。

完成记录：
- 基线：`f5c950d`
- 提交：`9bfb7b5`
- 改动文件：`tests/web/expense-quick-entry-ui.py`、`docs/development/evidence/expense-quick-entry-ui-20261202.json`、`docs/development/expense-entry-ux-plan.md`、`docs/development/task_plan.md`、`docs/development/progress.md`、`docs/development/findings.md`、`docs/TASKS.md`
- 验证：`npm.cmd test` 172/172 通过（宿主 2.60s）；`npm.cmd run typecheck` 通过；宿主标准 `npm.cmd run build`（含 `vue-tsc --noEmit` + `vite build` 61 模块，2.23s）通过（Codex 沙箱内用 `--configLoader native` 通过）；`python -X utf8 -m py_compile tests/web/expense-quick-entry-ui.py` 通过；临时隔离 Vite（`127.0.0.1:58145`，测后已关闭）运行 `tests/web/expense-quick-entry-ui.py --origin http://127.0.0.1:58145 --evidence docs/development/evidence/expense-quick-entry-ui-20261202.json --shots-dir "$env:TEMP\heji-t5-shots-20261202"` 全量通过（退出 0，覆盖 A/B × 1440/360/390px 六组视口共 36 条空/收起/展开/指定金额/503/412 无溢出及手机底部导航无遮挡校验，生成 42 张外部临时 PNG 截图并产出脱敏 JSON 证据）；`tests/web/mobile-book-navigation-ui.py --origin http://127.0.0.1:58145` 通过（退出 0）；协调者实际目检 6 张代表性截图（`a-1440-new-collapsed.png`、`a-360-normal-expanded.png`、`a-390-503-error.png`、`b-1440-split-details.png`、`b-360-empty.png`、`b-390-412-conflict.png`）确认无溢出、无截断、无遮挡。所有接口/WS 隔离，未连接真实 API 或 MySQL，未写入真实数据库；模拟 UI 证据不代表真实数据库或生产验收。
- Reviewer：首轮独立只读审查零 P0/P1、报告 1 项 P2（3 份开发文档仍称宿主构建与目检待复核）；同步该 3 份文档后经全新只读 Reviewer 复审结论：未发现 P0/P1/P2 问题（基线 `f5c950d`，范围仅 T5 指定 6 个文件，已排除 `.planning/`）。

## 邀请与加入账本

详细设计：[`development/invitation-join-ux-plan.md`](development/invitation-join-ux-plan.md)

### T6 — 实现邀请链接纯解析和单元测试

- 状态：完成
- 范围：新增同源 `/join#<token>` 链接解析函数及 Node 内置测试。
- Done When：合法链接提取 token；外站、错误路径、query、空 hash、错误长度和非法字符均拒绝；无效输入不触发请求且测试通过。

完成记录：
- 基线：`6488760`
- 提交：`418f31c`
- 改动文件：`apps/web/src/invitation-link.ts`、`tests/integration/invitation-link.test.ts`、`docs/TASKS.md`
- 验证：`node --test tests/integration/invitation-link.test.ts`（首轮 6/6；P1 回归先红 16 项失败后绿 26/26 通过）；宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（61 模块，1.47s）通过（Codex 沙箱内用 `--configLoader native` 通过）；未连接真实 API、WebSocket 或 MySQL，未写入 token，未安装依赖。
- Reviewer：首轮独立只读审查报告 2 项 P1（路径规范化点段/编码点段/反斜杠绕过、链接及 `origin` 内部控制字符绕过）；全新 Codex Writer 修复并补充 20 项回归用例后，经全新只读 Reviewer 复审结论：未发现 P0/P1/P2 问题（基线 `6488760`，范围仅 `apps/web/src/invitation-link.ts` 与 `tests/integration/invitation-link.test.ts`，已排除 `.planning/`）。

### T7 — 增加账本页加入入口

- 状态：完成
- 前置：T6 完成。
- 范围：在账本页增加可键盘操作的加入入口和邀请链接输入，导航复用现有 `/join`。
- Done When：空账本和已有账本均可找到入口；有效链接进入既有预览/确认；无效链接给出反馈且不请求 API；登录恢复流程不变。

完成记录：
- 基线：`0a4df58`
- 提交：`ede3b5f`（首轮实现与隔离回归）、`7e0bbf8`（模块级纯内存草稿与 `/books` 路由匹配变体修复）、`df44dd7`（补强预览失败/账号切换后的无独立 token 存储断言）
- 改动文件：`apps/web/src/views/BooksView.vue`、`apps/web/src/appearance.css`、`tests/web/invitation-join-ui.py`、`docs/TASKS.md`
- 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块）通过、`python -X utf8 -m py_compile tests/web/invitation-join-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/invitation-join-ui.py`（全部 8 项 PASS：已有/空账本入口、键盘 Tab/Escape/Enter 与焦点恢复、多类非法链接零请求/零存储/零日志、有效链接预览与明确确认、预览 410 返回保留内存草稿且无独立 token 存储残留、切换账号草稿隔离、`/books/` 与 `/Books` 变体取消导航反馈与焦点恢复、匿名登录恢复、A/B × 1440/360/390 无溢出）、`tests/web/mobile-book-navigation-ui.py` 与 `tests/web/expense-quick-entry-ui.py` 全部通过（退出 0）。所有接口/WS 隔离，未连接真实 API、WebSocket 或 MySQL；未新增依赖，未修改 `router.ts`、`JoinView.vue`、`MembersPanel.vue`、后端或数据库；模拟 UI 证据不代表真实数据库或生产验收。
- Reviewer：首轮独立只读审查报告 1 项 P1（`invitationLink` 仅存于组件实例导致预览失败返回丢失输入）和 1 项 P2（`path === '/books'` 未覆盖 `/books/`、`/Books` 变体）；经全新 Codex Writer 修复并补强预览失败/账号切换后存储无独立 token 断言后，最终经独立只读 Reviewer（`invoke-codex.ps1 -Action review`，含完整 `strict-review/SKILL.md` 与 `appearance-ui.py` 上下文）复审结论：未发现 P0/P1/P2 问题（基线 `0a4df58`，目标 `df44dd7`，范围仅 `BooksView.vue`、`appearance.css`、`invitation-join-ui.py`，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）。

### T8 — 增加邀请分享动作

- 状态：完成
- 前置：确认现有成员邀请界面和复制流程。
- 范围：保留复制/撤销，增加受浏览器能力检测保护的系统分享。
- Done When：不支持系统分享时仍可复制；用户取消分享不会意外复制或消费邀请；token 不进入日志或证据。

完成记录：
- 基线：`83a12a5`
- 提交：`d9458f1`（`feat(web): add capability-guarded invitation share action on members panel (T8)`）
- 改动文件：`apps/web/src/components/MembersPanel.vue`、`apps/web/src/appearance.css`、`tests/web/invitation-join-ui.py`、`docs/TASKS.md`
- 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块，905ms）通过、`python -X utf8 -m py_compile tests/web/invitation-join-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/invitation-join-ui.py`（T7 原 8 项 + T8 新 3 项共 11 项全部 PASS，覆盖「复制邀请链接」「分享邀请」「撤销邀请」、`navigator.share` / `canShare` 能力检测与降级、`AbortError` 取消及非取消失败均不意外复制/消费邀请且不透传底层异常、分享挂起期间撤销竞态、存储与控制台零 token 泄露、A/B × 1440/360/390 无溢出）、`tests/web/mobile-book-navigation-ui.py` 与 `tests/web/expense-quick-entry-ui.py` 全部通过（退出 0）。所有接口/WS 隔离，未连接真实 API、WebSocket 或 MySQL；未新增依赖，未提前实现 T9 二维码；Mock 证据不代表真实系统分享面板、跨设备或生产验收。
- Reviewer：独立只读审查（`invoke-codex.ps1 -Action review`，含完整 `strict-review/SKILL.md`、`BookView.vue`、`appearance-ui.py` 及契约上下文）结论：未发现 P0/P1/P2 问题（基线 `83a12a5`，目标 `d9458f1`，范围仅 `MembersPanel.vue`、`appearance.css`、`invitation-join-ui.py`，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）。

### T9 — 评估并实现本地二维码（依赖门禁）

- 状态：完成
- 前置：先向用户说明包名、npm 来源、用途和安装脚本风险，取得本任务的明确许可并完成审计。
- 范围：在浏览器本地生成与邀请链接相同内容的二维码；不调用外部二维码服务。
- Done When：编码内容与复制链接一致；回环地址明确标记仅本机可用；无外部请求；未获许可时保持阻塞，不安装依赖。

完成记录：
- 基线：`852836f`
- 依赖许可与审计：用户明确批准采用 `uqr@0.1.3`（MIT，npm 官方源 `https://registry.npmjs.org/uqr/-/uqr-0.1.3.tgz`，0 传递依赖，无 `preinstall`/`install`/`postinstall` 生命周期脚本）。执行 `npm.cmd install --ignore-scripts --save-exact --workspace @heji/web uqr@0.1.3` 后，`npm.cmd audit` 报 0 漏洞，`package-lock.json` 仅新增 `node_modules/uqr` 一项。
- 提交：`a8993b9`（`feat(web): add local invitation QR code with loopback notice using uqr (T9)`）、`2d1cd25`（`fix(web): harden QR origin/link strictness and mock-book-b test routes (T9)`）
- 改动文件：`apps/web/package.json`、`package-lock.json`、`apps/web/src/invitation-qr.ts`、`apps/web/src/components/InvitationQr.vue`、`apps/web/src/components/MembersPanel.vue`、`apps/web/src/appearance.css`、`tests/integration/invitation-qr.test.ts`、`tests/web/invitation-join-ui.py`、`docs/TASKS.md`、`docs/development/invitation-join-ux-plan.md`、`docs/development/task_plan.md`、`docs/development/progress.md`
- 验证：宿主 `npm.cmd test` 203/203 通过（含 `invitation-qr.test.ts` 5/5）、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（66 模块，1.44s）通过，`python -X utf8 -m py_compile tests/web/invitation-join-ui.py` 与 `git diff --check` 通过。宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/invitation-join-ui.py`（15/15 PASS，零事件监听器异常，覆盖本地 SVG 渲染与剪贴板/复制链接逐字符一致、回环地址「仅本机可用」提示、键盘展开/收起、撤销后生成 `TOKEN_B` 默认收起且矩阵更新、切换账本清除旧二维码、零外部请求、存储与控制台零 token 泄露、A/B × 1440/360/390 无溢出），以及 `tests/web/ui-polish-ux-ui.py`、`tests/web/mobile-book-navigation-ui.py` 与 `tests/web/expense-quick-entry-ui.py`，全部通过（退出 0）。实际目检 2 张仓库外临时 PNG 截图（`a-390-members-qr.png`、`b-1440-members-qr.png`），确认无溢出、白底静区锐利、回环提示清晰。所有接口/WS 隔离，无真实 API/数据库连接或写入。真实跨设备扫码与生产验收仍未实测。
- Reviewer：首轮独立只读审查（基线 `852836f`，目标 `a8993b9`）零 P0/P1，提出 4 项 P2（非法 `origin` 尾部反斜杠/`@` 拒绝、拒绝含首尾空白链接以保持与复制逐字一致、补齐撤销后再生成新邀请与切账本清理断言、补核 `package-lock.json`）。收口并补齐完整锁文件差异与上下文后，经全新独立只读 Reviewer 终审（基线 `852836f`，目标 `2d1cd25`，完整覆盖上述 8 个实现与测试文件，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`），未发现 P0/P1 问题，保留 3 项不阻断交付的可选 P2（`InvitationQr.vue` 降级分支文案、可选模拟截图遮罩二维码、独立第三方解码器反向解码断言）。

### T10 — 完成邀请流程隔离浏览器验收

- 状态：完成
- 前置：T6–T8 完成；T9 若未获依赖许可则明确标为未实现，不阻塞其余验收。
- 范围：无效/过期/撤销/已使用邀请，明确确认、复制/分享、空状态和 A/B 桌面/手机布局。
- Done When：隔离回归及项目测试、类型检查、构建通过；无真实 API、数据库、账号或邀请写入；验收记录不含 token。

完成记录：
- 基线：`a804b08`
- 提交：`30a838f`（`test(web): complete invitation join isolated acceptance and handoff (T10)`）
- 改动文件：`tests/web/invitation-join-ui.py`、`docs/development/evidence/invitation-join-ux-20261206.json`、`docs/development/invitation-join-ux-plan.md`、`docs/development/task_plan.md`、`docs/development/progress.md`、`docs/development/findings.md`、`docs/TASKS.md`（未修改业务源码或依赖；T9 本地二维码继续保持阻塞未实现）
- 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块，904ms）通过、`python -X utf8 -m py_compile tests/web/invitation-join-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `python -X utf8 tests/web/invitation-join-ui.py --origin http://127.0.0.1:58146 --evidence docs/development/evidence/invitation-join-ux-20261206.json --shots-dir "$env:TEMP\heji-t10-shots-20261206"` 全量 14/14 PASS（覆盖 T7/T8 原 11 项 + 服务端 404/410/409 状态矩阵、已加入/重新加入预览、同页邀请刷新、`mock-book-b` 隔离切换），同端口复跑 `tests/web/mobile-book-navigation-ui.py` 与 `tests/web/expense-quick-entry-ui.py` 全部通过（退出 0）；脱敏证据 JSON 核验 0 token/敏感信息残留，且明确标注 `t9LocalQr: "unimplemented_blocked_pending_dependency_approval"`；已实际目检 6 张仓库外临时 PNG 截图（`a-1440-books-dialog.png`、`a-360-books-empty-dialog-error.png`、`b-1440-members-share.png`、`b-390-members-share.png`、`a-390-join-preview.png`、`b-360-join-revoked.png`）确认无溢出、无截断。所有接口/WS 隔离，无真实 API/数据库/账号/邀请写入，不代表真实数据库、跨设备扫码、真实系统分享面板或生产验收。
- Reviewer：独立只读审查（`invoke-codex.ps1 -Action review`，含完整 `strict-review/SKILL.md`、`mysql-store.ts`、`JoinView.vue`、`appearance-ui.py` 及契约上下文，18 秒完成）结论：未发现 P0/P1/P2 问题，无待补上下文文件（基线 `a804b08`，目标 `30a838f`，范围仅上述 6 个 T10 文件，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）。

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

## UI 视觉与交互抛光

详细设计：[`development/ui-polish-ux-plan.md`](development/ui-polish-ux-plan.md)。T12–T15 均已按单任务流程串行完成并通过独立只读审查。实现严格限于 `apps/web/src/**` 与对应隔离回归 `tests/web/**`，零新依赖、不改领域/契约/API/数据库或财务、授权、窗口、幂等语义。

T12–T14 与 T1–T10 无业务组件文件冲突；但已有方案均涉及共享 `appearance.css`，不可理解为完全没有文件重叠。各任务按单任务流程串行执行，共享样式和隔离脚本按任务审查合并。

### T12 — 收紧账本页头与顶栏层次

- 状态：完成
- 前置：核对 T11 已完成的导航与余额显隐基线；与 T1–T10 无业务组件文件冲突，共享 CSS 避免并发修改。
- 范围：将返回/同步与标题/副信息收紧为两层，保留 `role="status"` 和状态文字；校准 B 样式有/无 `has-overview` 的网格行映射，压缩 ≤700px 顶部留白。保留既有手机顶栏记账隐藏和底部入口，不重做导航。
- 文件范围：`apps/web/src/views/BookView.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/ui-polish-ux-ui.py`（拟新增，后续任务递增维护）。
- Done When：A/B 桌面 1440px 与 360px/390px 手机正常/空/错隔离回归通过；页头紧凑、状态可读、B 网格无空行错位且无溢出，原导航、余额显隐、按钮可访问名称与路由参数不变；不破坏既有 UI 回归，复跑三项隔离回归并按专项说明核对 M4；`npm test`、`npm run typecheck`、`npm run build` 通过；无真实 API/数据库连接或写入。

完成记录：
- 基线：`bfa2be2`
- 提交：`cff95b0`（两层页头结构、B 网格行校准与 `ui-polish-ux-ui.py` 新增）、`14f05a9`（B 手机顶部留白收紧限定至 `:has(.book-workspace)` 并补全 700/701/1000/1001 断点与 A/B 全矩阵空/错恢复断言）
- 改动文件：`apps/web/src/views/BookView.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`
- 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块）通过、`python -X utf8 -m py_compile tests/web/ui-polish-ux-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/ui-polish-ux-ui.py`（覆盖 A/B × 1440/360/390 正常/空/503 错误重试恢复、B 样式 1001/1000/701/700 断点边界、connecting/live/offline 同步态、长标题自然换行、归档四槽/非归档五槽导航、键盘焦点与无溢出）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/expense-quick-entry-ui.py` 与 `tests/web/invitation-join-ui.py` 全部通过（退出 0）；实际目检 4 张仓库外临时 PNG 截图（`a-1440-overview-header.png`、`b-1440-overview-header.png`、`b-390-members-header.png`、`a-360-archived-header.png`）确认两层页头紧凑、B 右侧总览与页签对齐零多余空行、B 390px 非总览页头稳居顶部无错行。`tests/web/appearance-ui.py` 与 `tests/web/appearance-refinement-ui.py`（输出重定向至临时目录不覆盖旧证据）已实际复跑，均仅失败于早于 T12（T2/T3 快速记账文案变更引入）的旧定位器（“新增开销”与“备注”），未出现 T12 新增失败；`tests/m4/m4-preview-stale-ui.py` 仅做只读兼容性核对（保留 `?tab=settlement` 与结算按钮，未触碰结算组件），原真实 API 脚本未自动运行。所有接口/WS 隔离，无真实 API/数据库连接或写入。
- Reviewer：首轮独立只读审查零 P0/P1、提出 2 项 P2（B 手机顶部留白限定 `:has(.book-workspace)`、补全中间断点及空/错矩阵）；收口后经独立只读终审（`invoke-codex.ps1 -Action review`，含完整 `strict-review/SKILL.md`、`appearance-ui.py`、`m4-preview-stale-ui.py` 及契约上下文，16 秒完成）结论：未发现 P0/P1/P2 问题，无待补上下文文件（基线 `bfa2be2`，目标 `14f05a9`，范围仅上述 4 个 T12 文件，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）。

### T13 — 增强统计页占比条与快捷期间

- 状态：完成
- 前置：核对现有 `filter()` / `reset()`、日期校验与报表请求；与 T1–T10 无业务组件文件冲突，共享 CSS 串行合并。
- 范围：增加本月/上月/近30天/全部日期快捷项、本地自然日填值与 `aria-pressed`，手动改日期取消高亮；分类占比条/百分比、垫付承担双指标对齐、相对最高承担金额的排行底色条。使用 BigInt 安全比例及现有 `money()`，不声称百分比合计必为 100%，保留名次与退出标记。
- 文件范围：`apps/web/src/components/ReportPanel.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/ui-polish-ux-ui.py`。
- Done When：A/B 桌面 1440px 与 360px/390px 手机正常/空/错隔离回归通过；覆盖跨月/年/闰年、本地日期、非法区间不请求、手动取消高亮、零金额不除零与大额安全比例，小数不折断；不破坏既有 UI 回归，复跑三项隔离回归并按专项说明核对 M4；`npm test`、`npm run typecheck`、`npm run build` 通过；无真实 API/数据库连接或写入。

完成记录：
- 基线：`71fcce2`
- 提交：`5b50a26`（`feat(web): add report period presets, BigInt ratio bars, and metric alignment (T13)`）
- 改动文件：`apps/web/src/components/ReportPanel.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`
- 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块）通过、`python -X utf8 -m py_compile tests/web/ui-polish-ux-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/ui-polish-ux-ui.py`（T12 原断言 + T13 全量断言通过，覆盖 2024 闰年 2 月与 2025 跨年本地自然日快捷期间、手动改日期取消高亮且同值不自动重选、非法区间零请求、零消费 0% 不除零、大额 `300000000000000003` 分三等分 `33.3%` BigInt 安全比例、并列名次与已退出标记、单行小数不折断、A/B × 1440/360/390 正常/零消费/503 重试无溢出）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/expense-quick-entry-ui.py` 与 `tests/web/invitation-join-ui.py` 全部通过（退出 0）；实际目检 2 张仓库外统计页 PNG 截图（`a-1440-reports-polish.png`、`b-360-reports-polish.png`）确认极端大额与超长姓名下无溢出、无金额折断。既有旧外观回归（`appearance-ui.py`、`appearance-refinement-ui.py`）的既有旧定位器问题同 T12 记录（早于本专项，T13 未改动其相关组件）；`tests/m4/m4-preview-stale-ui.py` 仅作只读兼容性核对，真实 API 脚本未自动运行。所有接口/WS 隔离，无真实 API/数据库连接或写入。
- Reviewer：独立只读审查（`invoke-codex.ps1 -Action review`，含完整 `strict-review/SKILL.md`、`appearance-ui.py`、`m4-preview-stale-ui.py` 及契约上下文）结论：未发现 P0/P1/P2 问题（基线 `71fcce2`，目标 `5b50a26`，范围仅上述 4 个 T13 文件，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）。

### T14 — 优化结算页布局平衡与确认聚焦

- 状态：完成
- 前置：核对既有 `useSuggestion()`、窗口与过期预览保护；与 T1–T10 无业务组件文件冲突，共享 CSS 串行合并。
- 范围：结算双栏顶部对齐，他人付款建议加「待对方付款」且无误导按钮，待本人核对项加温和强调；预览成功在 `nextTick()` 后滚动并聚焦标题，尊重减少动态效果；预填聚焦金额输入并反馈但不提交；收紧窗口条带，全部原窗口/防呆逻辑与按钮文案不变。
- 文件范围：`apps/web/src/components/SettlementPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- Done When：A/B 桌面 1440px 与 360px/390px 手机正常/空/错隔离回归通过；身份提示、成功/失败聚焦、预填不提交、减少动态效果、倒计时/勾选/防连点/可见性补查与过期重核对均有断言；不破坏既有 UI 回归，复跑三项隔离回归，隔离覆盖 M4 行为但不运行其真实 API 脚本；`npm test`、`npm run typecheck`、`npm run build` 通过；无真实 API/数据库连接或写入。

完成记录：
- 基线：`4ad8ac5`
- 提交：`90b7c4d`（结算双栏顶部对齐、他人付款「待对方付款」提示、待本人核对左侧边条与文字区分、预览/预填聚焦、紧凑窗口条带及 `ui-polish-ux-ui.py` 扩充）、`28eee0b`（预览聚焦提前至 `nextTick()` 不等待 `syncWindow()`、移焦/切页取消聚焦保护，以及显式等待响应与 `hidden->visible` 回归补强）
- 改动文件：`apps/web/src/components/SettlementPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`
- 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块，1.06s）通过、`python -X utf8 -m py_compile tests/web/ui-polish-ux-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/ui-polish-ux-ui.py`（T12/T13 原断言 + T14 结算全量断言通过，覆盖 A/B × 1440/360/390 正常/空/503 错误恢复/归档、A 1440 左栏不拉伸且 `.report-columns` 未受影响、「待对方付款」无误导按钮、预填零 POST 并聚焦金额、普通/冲正待自己与待对方核对边条与按钮权限、默认 `smooth` 与 `prefers-reduced-motion: reduce` 下 `auto` 滚动聚焦、预览 503/刷新账本/`hidden->visible` 补查/延迟移焦切页均不抢焦点、隔离模拟 `PREVIEW_STALE` 单次刷新/清勾选/重确认与 `Idempotency-Key` 轮换、短时窗口防连点/倒计时/切页补查/到期禁用/关闭窗口）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/expense-quick-entry-ui.py` 与 `tests/web/invitation-join-ui.py` 全部通过（退出 0）；实际目检 2 张仓库外临时 PNG 截图（`a-1440-settlement-polish.png`、`b-360-settlement-preview.png`）确认无溢出、无截断、双栏顶部对齐与窗口条带紧凑。`tests/web/appearance-ui.py` 结算专项 `settlement()` 隔离实测 2/2 通过（普通结算预览与短时窗口勾选切换保留），其全量入口（输出重定向至临时目录）与 `tests/web/appearance-refinement-ui.py` 均仅在早于 T14（T2/T3）的既有旧定位器（`button[name="新增开销"]` 与 `textbox[name="备注"]`）处停止，无 T14 新退化，仓库旧证据未改写；`tests/m4/m4-preview-stale-ui.py` 为真实 API 写入脚本未运行，仅作只读兼容性核对并在 `ui-polish-ux-ui.py` 隔离覆盖其关键行为。所有接口/WS 隔离，无真实 API/数据库连接或写入。
- Reviewer：首轮独立只读审查（基线 `4ad8ac5`，目标 `90b7c4d`）零 P0/P1、提出 3 项 P2（预览聚焦不等待 `syncWindow()` 与期间移焦/切页保护、刷新/可见性断言显式等待响应、补跑两项旧基线）；收口并补齐完整样式与基线上下文后，经全新独立只读 Reviewer 终审（基线 `4ad8ac5`，目标 `28eee0b`，范围仅上述 3 个 T14 文件，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）结论：未发现 P0/P1 问题，保留 2 项不阻断交付的可选 P2（预览挂起期间“移焦至控件后再失焦回 `body`”极边缘路径、以及布局用例补充合法大额金额样本）。

### T15 — 打磨明细行排布与操作历史空态

- 状态：完成
- 前置：建议排在 T5 与 T8 之后执行，避免与快速记账和邀请分享并发修改 `ExpensePanel.vue` / `MembersPanel.vue`；共享 CSS 与隔离脚本同样串行合并。
- 范围：垫付者/录入者相同时副标题去重；桌面/手机明细行紧凑，390px 下详情按钮不独占第三行，保留语义按钮及可访问名称；最近开销金额单行；历史增加 `auditLoading` 与无错误、未加载且 `audit.length === 0` 时的说明，保留错误重试。
- 文件范围：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/MembersPanel.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- Done When：A/B 桌面 1440px 与 360px/390px 手机正常/空/错隔离回归通过；本人垫付/代录文案、长文本/大额排布、详情键盘操作、历史加载/空/错误重试可验证，无溢出或金额折行；不破坏既有 UI 回归，复跑三项隔离回归并按专项说明核对 M4；`npm test`、`npm run typecheck`、`npm run build` 通过；无真实 API/数据库连接或写入。
- 完成记录：
  - 基线：`9a652e0`
  - 提交：`5094ad9`（`feat(web): compact expense rows, deduplicate byline, and add audit loading/empty states (T15)`）
  - 改动文件：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/MembersPanel.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`、`docs/development/ui-polish-ux-plan.md`、`docs/development/progress.md`
  - 验证：宿主 `npm.cmd test` 198/198 通过、`npm.cmd run typecheck` 通过、标准 `npm.cmd run build`（62 模块，1.14s）通过、`python -X utf8 -m py_compile tests/web/ui-polish-ux-ui.py` 与 `git diff --check` 通过；宿主临时隔离 Vite（`127.0.0.1:58146`，测后 `PORT_58146_LISTEN=0`）下运行 `tests/web/ui-polish-ux-ui.py`（T12–T14 原断言 + T15 全量断言通过，覆盖 A/B × 1440/360/390 明细正常/空/503 错误恢复、本人垫付去重与代录显示、作废标记、390px/360px 手机两行排布且「查看详情」不独占第三行、键盘 Tab/Enter 与 `busy` 禁用、大额 `¥1000000.00` 单行不折断、总览最近开销与成员净额 360px 零溢出、操作历史加载/空态/503 错误重试/成功列表严格互斥）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/expense-quick-entry-ui.py` 与 `tests/web/invitation-join-ui.py`（14/14）全部通过（退出 0）；实际目检 3 张仓库外临时 PNG 截图（`a-390-expenses-polish.png`、`b-360-overview-polish.png`、`a-390-members-audit-empty.png`）确认无溢出、无截断。`tests/web/appearance-ui.py` 与 `tests/web/appearance-refinement-ui.py`（输出隔离，仓库旧证据未改写）均仅在早于 T15（T2/T3）的既有旧定位器（`button[name="新增开销"]` / `textbox[name="备注"]`）处停止，无 T15 新退化；`tests/m4/m4-preview-stale-ui.py` 为真实 API 写入脚本未运行，仅作只读兼容性核对。所有接口/WS 隔离，无真实 API/数据库连接或写入。
  - Reviewer：独立只读审查（`invoke-codex.ps1 -Action review`，基线 `9a652e0`，目标 `5094ad9`，范围仅上述 5 个 T15 实现与测试文件，已排除工作区 `docs/GEMINI-CODEX-WORKFLOW.md` 与 `.planning/`）结论：未发现 P0/P1 问题，保留 3 项不阻断交付的可选 P2（键盘连续重试焦点恢复、乱序请求/切账本并发测试、桌面/手机额外坐标断言）；已核实 `apps/web/src/main.ts` 导入顺序（`appearance.css` 位于 `m3.css` 之后）。

上述三项既有隔离回归指 `tests/web/appearance-ui.py`、`tests/web/appearance-refinement-ui.py`、`tests/web/mobile-book-navigation-ui.py`；`tests/m4/m4-preview-stale-ui.py` 为真实 API 脚本，仅只读核对并在 `tests/web/**` 隔离覆盖其关键行为，不得把未运行写成通过。验收矩阵及证据输出限制统一遵循专项方案。

## 纸面质感 UI 重构

按 T16 → T17 → T18 → T19 串行执行，每项前置为上一项完成。各项 Done When 均覆盖专项方案的 A/B × 1440px、360px、390px 正常、空、错误状态，以及 `npm test`、`npm run typecheck`、`npm run build` 和 `tests/web/` 下的 `ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py` 四套隔离回归。 [专项方案与验收要求](development/paper-ledger-ui-plan.md)

### T16 — 纸面 Token、A/B 气质分化、金额排版与底栏收编（模块 1）

- **状态** `完成`
- **前置**：T15 完成。
- **范围**：A/B Design Tokens 升级与气质分化。B 彻底去弥散投影，圆角 2–4px，采用 1px 发丝实线、3px double 会计双底线和 1px dashed 票据虚线，右侧 280px 摘要栏使用微冷纸灰底，Hero 去大色块并改为顶部极细强调线。A 将卡片弥散阴影改为明度差与留白倍率，并弱化左侧栏厚重感。精细金额排版为 Hero 主金额 `¥` 缩至 0.56em、微抬并降透明度，`.xx` 缩至 0.68em、约 0.72 透明且保留两位小数与 `tabular-nums`；列表金额整数与小数严格同字号同基线、仅降低小数透明度至约 0.62，零空白换行以兼容单行 Range 检测与精确文本断言。主按钮增加顶部内高光与按压微下沉，时长 150ms、曲线 `cubic-bezier(0.16, 1, 0.3, 1)`；提供高对比兼容焦点环（`outline: 2px solid transparent` + `box-shadow`），`prefers-reduced-motion` 下动效全归零。将 `m3.css` 手机底栏硬编码蓝色收编为 A/B 主题变量，并同步更新 `AppearanceSettings.vue` 的 A/B 预览缩略图配色与纸面语言。
- **文件范围**：`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`apps/web/src/components/AppearanceSettings.vue`、`apps/web/src/views/BookView.vue`、`apps/web/src/finance.ts`。
- **Done When**：A/B 纯 CSS 切换不丢态；Hero 与列表金额无折断、无空格偏差；`m3.css` 手机底栏无旧蓝残留；`npm test`、`npm run typecheck`、`npm run build` 及四套隔离回归全部通过。
- **完成记录**：基线 `d059f99`，提交 `862b6ea`；宿主 `npm test`（203/203）、`npm run typecheck`、`npm run build`（66 模块）及 4 套隔离 Playwright 回归（`ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`，端口 `58147` 测后关闭）全部通过；独立只读 Reviewer 结论零 P0/P1（2 项 P2 优化于 T17 收口）。

### T17 — 公共入口样张、实体书脊账本卡与手机顶栏瘦身（模块 2）

- **状态** `完成`
- **前置**：T16 完成。
- **范围**：`AuthView.vue` 左侧升级为“核心主张 + 纯 HTML/CSS 静态微型示例对账票据”，明确标为示例票据，金额等宽并显示已核对标记，`<=700px` 自动隐藏以保留首屏登录框。`BooksView.vue` 取消单字灰底方块，改为左侧 4–5px、按账本 ID 稳定映射的低饱和书脊色条和 1px dashed 底部操作分隔；废除底部通栏大白卡，改为卡片网格末尾等高内联虚线新建卡，保留可见 `<h2>创建新账本</h2>` 与原表单，零破坏 `invitation-join-ui.py`。`App.vue` 与 `appearance.css` 在 `<=700px` 且进入 `/books/:id` 时收紧重复顶栏，保留 `.book-utility-bar` 位于 `.book-heading` 之上，并保留完整文字 `role="status"` 同步态以释放首屏空间。
- **文件范围**：`apps/web/src/views/AuthView.vue`、`apps/web/src/views/BooksView.vue`、`apps/web/src/App.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：A/B × 1440/360/390px 下 `/login`、`/books`、`/books/:id` 无溢出；新建卡及既有邀请、导航、页头断言全通过；四套隔离回归及项目构建全绿。
- **完成记录**：基线 `862b6ea`，提交 `15ff6ae`（同步收口 T16 P2 焦点环高对比与 B 右栏大额字号自适应，以及首轮审查 `.create-book-card` 外边距清零与 44px 触控高度断言）；宿主 `npm test`（203/203）、`npm run typecheck`、`npm run build` 及 4 套隔离 Playwright 回归（含 `t17_layout_cases`，端口 `58148` 测后关闭）全部通过；独立只读复审结论零 P0/P1。

### T18 — 结算页行动阶梯、30 秒锁窗进度条与 Toast/Banner 分层（模块 3）

- **状态** `完成`
- **前置**：T17 完成。
- **范围**：`SettlementPanel.vue` 建立三层行动阶梯。第 1 层待自己核对强强调，采用左侧 3px 实色边与主按钮，待对方核对明显降权但保留文字状态；第 2 层双栏联单视觉衔接，保留 `.settlement-columns > section` 与 `align-items: start` 兼容 T14，预填金额聚焦并叠加 1.1s 柔和浅底色淡出高亮动画，`prefers-reduced-motion` 下静默跳过；第 3 层收紧顶部净余额为紧凑水平条，底部已确认转账改为独立 `.confirmed-transfer-list` 归档流水样式，避免与待确认 `.transfer-list` 串位。删减多余眉标，改为标题右侧 12px 弱化副注。30 秒锁窗条带改为温和琥珀浅底、等宽倒计时和由响应式 `remaining / 30` 驱动的细进度条，不使用写死 30s 的 CSS 关键帧。实现轻量悬浮 Toast，保留 `role="status"`、驻留 ≥4s、悬停/聚焦不消失且不顶跳页面，承接已填入建议金额、已复制/分享邀请、开销保存/作废等瞬时反馈；持久/风险提示统一为 `1px` 细框与左侧 `3px` 语义色条的 Inline Banner。
- **文件范围**：`apps/web/src/toast.ts`（新增轻量状态）、`apps/web/src/App.vue`、`apps/web/src/components/SettlementPanel.vue`、`apps/web/src/components/MembersPanel.vue`、`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：T14 全部断言、锁窗/预览/`PREVIEW_STALE`、Toast `role="status"` 与 A/B 窄屏无遮挡均通过；四套隔离回归及项目构建全绿。
- **完成记录**：基线 `15ff6ae`，提交 `67eaab9`；已完成预填高亮绑定、Toast 悬停/焦点独立暂停与排队去重、顶部悬浮防遮挡、412 冲突核对与分享降级内联 Banner 保留；宿主 `npm test`（203/203）、`npm run typecheck`、`npm run build`（67 模块）及 4 套隔离 Playwright 回归（含 `t18_settlement_toast_cases`，端口 `58149` 测后关闭）全部通过；独立只读复审结论零 P0/P1。

### T19 — 明细色点与分页月分组、零依赖手写 SVG 统计与终验（模块 4）

- **状态** `完成`
- **前置**：T18 完成。
- **范围**：`ExpensePanel.vue` 去掉满屏灰胶囊，改为固定消费分类 6px 低饱和语义色点并紧邻文字标签；增加银行账单式安全按月分组头（`YYYY年MM月`），保证 `.expense-rows > li` 仍精确对应每笔开销行。有 `nextCursor` 时末月隐藏残缺小计，其余月份标注「已加载 N 笔 · BigInt 精确小计」；保留作废删除线、冻结态与归档只读。`ReportPanel.vue` 新增纯 Vue + 原生 `<svg>` 分类构成极细环形图 Donut，与右侧分类明细及 `.category-bar-fill` 共存，圆心展示分类笔数或精简标签，超大期间总额留在标题区且不溢出。成员垫付 vs 承担改为同起点双条正向对比，不做居中 0 轴净差并严守财务口径。覆盖零消费、单分类、极端大额及 360/390px 窄屏上下堆叠降级。
- **文件范围**：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/ReportPanel.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：四套隔离回归、项目测试/类型检查/构建 100% 通过，并完成内置浏览器 A/B × 桌面/手机真实视觉终验。
- **完成记录**：基线 `67eaab9`，提交 `01633d5`（终验目检顺手校准 `<=700px` `.book-utility-bar` 垂直居中）；宿主 `npm test`（203/203）、`npm run typecheck`、`npm run build`（67 模块）及 4 套隔离 Playwright 回归（含 `t19_expense_report_cases`）全部通过；独立只读 Reviewer 结论零 P0/P1；已实机渲染目检 A/B × 1440px / 390px 下 `/login`、`/books` 及总览/明细/结算/统计全部页面，确认对比度、对齐、留白与零遮挡达标。所有接口/WS 隔离，无真实 API/数据库连接或写入。

## 手账风 UI 全面重构（路线 2）

按 T20 → T21 → T22 → T23 → T24 串行执行，每项前置为上一项完成。详细设计与不可妥协红线见 [手账风 UI 全面重构方案](development/journal-ui-refactor-plan.md)。

### T20 — 视觉底座、三套手账主题与公共原子组件（Phase 1）

- **状态** `完成`
- **前置**：T19 完成且专项方案已登记。
- **范围**：落地 3 套暖纸手账主题 CSS Variables（`a` 暖纸苔绿默认 / `b` 晨雾墨蓝 / `c` 暖杏陶土）、语义色/分类粉彩色/圆角/暖色弥散阴影/柔和聚焦环/数字 `tabular-nums` 规范；`appearance.ts` 扩展 `'a' | 'b' | 'c'`；新增 `ui-visuals.ts`（6 组莫兰迪头像色板确定性 UTF-8 FNV-1a + 账本封面智能 Emoji 映射与 `localStorage` 自定义覆盖）；新增零依赖公共原子组件 `components/ui/`（`AppIcon`、`AmountText`、`CategoryBadge`、`MemberAvatar`、`AvatarStack`、`LedgerCoverIcon`、`EmptyState`、`UiModal`、`UiDrawer`）；升级 `AppearanceSettings.vue` 为 3 张手账主题微缩预览卡并支持实时换肤；补齐 `ui-appearance.test.ts` 与 `ui-visuals.test.ts` 单测。本轮在 `appearance.css` 中保持旧变量别名与既有页面布局兼容，不提前破坏未重构页面与现有 4 套隔离回归。
- **文件范围**：`apps/web/src/appearance.ts`、`apps/web/src/ui-visuals.ts`、`apps/web/src/appearance.css`、`apps/web/src/components/AppearanceSettings.vue`、`apps/web/src/components/ui/*`、`tests/integration/ui-appearance.test.ts`、`tests/integration/ui-visuals.test.ts`、`tests/web/appearance-ui.py`（仅同步 4 套隔离回归共用的 `choose()` 三套主题名称定位器）。
- **Done When**：3 套主题实时切换不丢态且非法偏好回退 `'a'`；全部公共原子组件强类型零报错、`<AppIcon>` 统一 `viewBox="24"` / `stroke-width="1.8"`；零新依赖；`npm test`、`npm run typecheck`、`npm run build` 与 4 套隔离回归全部通过；独立只读 Reviewer 零 P0/P1。
- **完成记录**：
  - 基线：`af272b3`；提交：`bb63c7b`、`6f402ee`、`fe913d5`、`615f12b`、`d3f9e62`、`42d9480`、`23d1146`
  - 验证：宿主 `npm.cmd test` 210/210 通过、`npm.cmd run typecheck` 通过、`npm.cmd run build`（69 模块，1.10s）通过、`git diff --check` 通过；临时隔离 Vite（`127.0.0.1:58150`，测后关闭）运行 `ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`（15/15）及 `a/b/c` 三主题 × `1440/390/360px` 实时切换与 `c` 冷启动恢复校验全部通过；所有接口/WS 隔离，无真实 API/数据库写入；`UiModal`/`UiDrawer` 浏览器交互回归将在 T21/T22 正式挂载后补齐。
  - Reviewer：多轮独立只读审查收口原生 `<dialog>` 顶层模态栈、焦点恢复链、`method="dialog"` 拦截、异步 `close` 重排消费与 UTF-8 FNV-1a 后，终审结论 **0 P0 / 0 P1**（保留 3 项不阻断交付的可选 P2，已排除工作区无关改动）。

### T21 — 单骨架吸顶顶栏、五平级 Tab、手机五槽底栏与首页手账封面墙（Phase 2）

- **状态** `完成`
- **前置**：T20 完成。
- **范围**：移除左侧固定侧边栏，落地吸顶顶栏（品牌 Logo + 账本快速切换胶囊下拉 + 4 态同步胶囊 + 调色盘主题按钮 + 用户彩色头像菜单）与 `max-width: 960px` 居中画布；`BookView.vue` 桌面端升级为 5 个平级胶囊 Tab（`总览` / `开销明细` / `结算与确认` / `统计分析` / `成员与记录`），将概览主卡移入 `总览` 消除切 Tab 跳动；`<= 700px` 手机端采用底部固定 5 槽导航（含居中突出 `+ 记一笔`、归档 4 槽）并为页面底部预留充足 `padding-bottom`（含 `env(safe-area-inset-bottom)`）；重构 `BooksView.vue` 为手账封面墙 + 虚线 `+ 新建一本账` 轻弹窗 + 手账风「加入账本」弹窗（保留同源链接校验、按账号隔离内存草稿与 `/join` 确认链路）；同步迁移 `mobile-book-navigation-ui.py`、`invitation-join-ui.py` 与 `ui-polish-ux-ui.py` 对应断言。
- **文件范围**：`apps/web/index.html`（补充 `viewport-fit=cover` 配合底部安全区）、`apps/web/src/api.ts`（增加 `sessionGeneration` 防旧账号迟到 401 误清当前会话）、`apps/web/src/book-topbar.ts`（新建顶栏账本与同步共享态）、`apps/web/src/App.vue`、`apps/web/src/components/AppearanceSettings.vue`、`apps/web/src/components/ui/UiModal.vue`、`apps/web/src/components/ui/UiDrawer.vue`、`apps/web/src/views/BookView.vue`、`apps/web/src/views/BooksView.vue`、`apps/web/src/appearance.css`、`apps/web/src/m3.css`、`tests/web/mobile-book-navigation-ui.py`、`tests/web/invitation-join-ui.py`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：3 主题 × 1440/390/360px 零横向溢出、切 5 Tab 页头零跳动、手机底栏零遮挡、同步 4 态可读、加入与邀请流程全通过；项目测试/构建及 4 套隔离回归全绿；独立只读 Reviewer 零 P0/P1。
- **完成记录**：
  - 基线：`a95a875`；提交：`7b075b1`、`5e03735`、`b659648`
  - 验证：宿主 `npm.cmd test` 210/210 通过、`npm.cmd run typecheck` 通过、`npm.cmd run build`（86 模块，1.18s，CSS 瘦身至 80.08kB）通过、`git diff --check` 通过；临时隔离 Vite（`127.0.0.1:58152`，测后关闭）运行 `ui-polish-ux-ui.py`（覆盖 3 主题 × 1440/701/700/360/390px、点击 5 平级 Tab 零跳动、顶栏账本切换/同步胶囊/头像菜单、`BooksView` 新建弹窗焦点与滚动锁）、`mobile-book-navigation-ui.py`（A/B/C × 1440/390/360px 5 槽/归档 4 槽与底栏防遮挡）、`invitation-join-ui.py`（15/15）与 `expense-quick-entry-ui.py` 全部通过；所有接口/WS 隔离，无真实 API/数据库写入；`stopped` 同步态专项与实机安全区设备目检留待 T24 终验补齐。
  - Reviewer：多轮独立只读审查收口账号代次 401 防护、跨账号账本缓存隔离、`UiDrawer` 右贴边独立样式、创建弹窗提交锁与弹窗内报错、顶栏合规展开语义与同步按钮原生角色后，终审结论 **0 P0 / 0 P1**（保留 4 项不阻断交付的可选 P2，已排除工作区无关改动）。

### T22 — 「记一笔」极速弹窗、右侧详情抽屉与总览 Bento 布局（Phase 3）

- **状态** `完成`
- **前置**：T21 完成。
- **范围**：新增 `ExpenseModal.vue`（桌面 `460px` 弹窗 / 手机贴底 Bottom Sheet、Dirty Check 内置确认条、`Cmd/Ctrl+Enter`、金额自动聚焦与严格输入校验、分类胶囊、头像 Chip 选付款人/分摊人、`EQUAL`/`EXACT` 实时校验与一键补齐、日期胶囊、失败保留草稿、成功 Toast 与 1.2s 高亮）与 `ExpenseDrawer.vue`（右侧 `420px` 详情/编辑/历史/作废抽屉，完整保留 `frozen` 冻结态、非录入人只读、412 冲突保草稿与版本刷新、归档只读及异步会话归属守卫）；移除原页内联表单；重构 `OverviewPanel.vue`（钱包感英雄主卡 + 7:5 Bento 最近开销与成员净额）与 `ExpensePanel.vue`（紧凑胶囊筛选 + 安全月分组头）；同步迁移 `expense-quick-entry-ui.py`、`mobile-book-navigation-ui.py` 与 `ui-polish-ux-ui.py`。
- **文件范围**：`apps/web/src/components/ExpenseModal.vue`、`apps/web/src/components/ExpenseDrawer.vue`、`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/views/BookView.vue`、`apps/web/src/appearance.css`、`tests/web/expense-quick-entry-ui.py`、`tests/web/mobile-book-navigation-ui.py`、`tests/web/ui-polish-ux-ui.py`。
- **Done When**：新建 6 状态机 + 412/冻结/作废/归档/分页末月保护全覆盖；`npm test`、`npm run typecheck`、`npm run build` 及 4 套隔离回归全绿；独立只读 Reviewer 零 P0/P1。
- **完成记录**：
  - 基线：`061e786`；提交：`71fce49`、`646afc5`
  - 验证：宿主 `npm.cmd test` 210/210 通过、`npm.cmd run typecheck` 通过、`npm.cmd run build`（101 模块，1.02s，CSS 94.13kB / JS 245.85kB）通过；临时隔离 Vite（`127.0.0.1:58153`，测后关闭）运行 `mobile-book-navigation-ui.py`、`invitation-join-ui.py`（904 次模拟 API / 86 次模拟 WS 全绿）、`expense-quick-entry-ui.py`（A/B/C × 1440/360/390px 弹窗严格金额校验、Dirty Check 双分支、成员芯片与末人保护、BigInt 均分/指定金额/补齐、EXACT 展开与收起 503 同键重试、抽屉编辑/冻结/只读/归档全控件禁用、412 完整恢复与防遮挡全绿）与 `ui-polish-ux-ui.py`（T12–T15/T17–T19 全绿）全部通过；零新依赖、零后端/数据库改动，所有接口/WS 隔离，模拟回归不代表真实数据库或生产验收。
  - Reviewer：首轮独立只读审查报告 6 项 P1（`ExpenseModal` 静默改写非法金额、`ExpenseDrawer` 异步刷新缺少会话归属守卫及 4 项回归测试覆盖退化）；全部修复并补强回归后，第二轮独立只读审查（Commit `646afc5`）结论 **0 P0 / 0 P1**（保留 5 项不阻断交付的可选 P2，已排除工作区无关改动）。

### T23 — 结算流向卡片、暖色统计看板与成员时间轴页（Phase 4A）

- **状态** `完成`
- **前置**：T22 完成。
- **范围**：重构 `SettlementPanel.vue`（横向净额芯片卡、待确认操作卡、流向条建议一键回填高亮、头像点选收款人表单、日期胶囊，完整保留预览核对/30 秒锁窗倒计时/勾选门禁/`PREVIEW_STALE`/拒绝/取消/冲正）；重构 `ReportPanel.vue`（删除冗余「查看全部日期」按钮、日期胶囊、粉彩环形图与双色成员条，沿用 BigInt 安全比例）；重构 `MembersPanel.vue`（成员卡 + 邀请面板保留复制/系统分享/本地二维码/撤销 + 账本设置/改名/归档/退出 + 时间轴账本动态）；同步更新 `ui-polish-ux-ui.py` 与 `invitation-join-ui.py`。
- **文件范围**：`apps/web/src/components/SettlementPanel.vue`、`apps/web/src/components/ReportPanel.vue`、`apps/web/src/components/MembersPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`tests/web/invitation-join-ui.py`。
- **Done When**：锁窗/预览/`PREVIEW_STALE`/建议回填不自动提交/BigInt 零除零/本地二维码零外链全绿；项目测试/构建及 4 套隔离回归全绿；独立只读 Reviewer 零 P0/P1。
- **完成记录**
  - 基线 `a35b715`，实现提交 `45797d0`。独立只读审查覆盖上述六个文件的工作区差异。首轮两项 P2 已补齐图例色点和双收款人切换验证，复审无 P0/P1/P2。
  - `npm.cmd test` 210/210 通过，`npm.cmd run typecheck`、`npm.cmd run build`（101 模块）及 `git diff --cached --check` 通过。
  - 临时 Vite（127.0.0.1:58154，已关闭）下的 `ui-polish-ux-ui.py`、`invitation-join-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py` 均退出 0。覆盖三主题结算布局、建议更换收款人且零提交、预览过期与锁窗、统计零值、成员动态和邀请二维码。界面抛光脚本报告断言通过，同时出现 Playwright 异步 `Target closed` 异常，原因未确认。API 和 WebSocket 均为模拟，未做真实数据库或生产验收。

### T24 — 全站去后台化文案核对、旧 CSS 收敛与三主题实机终验（Phase 4B）

- **状态** `完成`
- **前置**：T23 完成。
- **范围**：全站核对去后台化文案对照表、清理残留灰色眉标与 `m1/m2/m3.css` 冗余冲突样式，校准 `AuthView.vue` / `JoinView.vue` 手账风一致性；在 3 套主题（`a/b/c`）× 1440px / 390px / 360px 完成实机浏览器视觉终验（含弹窗、抽屉、正常/空/错态与底部安全区）。
- **文件范围**：`apps/web/src/views/AuthView.vue`、`apps/web/src/views/JoinView.vue`、`apps/web/src/m1.css`、`apps/web/src/m2.css`、`apps/web/src/m3.css`、`apps/web/src/appearance.css`、`tests/web/*`。
- **Done When**：4 套隔离回归 + 项目测试/类型检查/构建 100% 通过，完成 3 主题实机视觉目检，独立只读 Reviewer 零 P0/P1。
- **完成记录**
  - 基线 `5c25943`，实现提交 `d918035`。经用户明确授权补充 `SettlementPanel.vue`、`ReportPanel.vue`、`MembersPanel.vue` 的文案、展示与无障碍属性，财务逻辑不变。独立只读审查及复审覆盖本轮 13 个文件，未发现 P0/P1/P2。
  - `npm.cmd test` 210/210 通过，`npm.cmd run build` 内含 TypeScript 与 Vue 类型检查，构建 101 模块通过，`git diff --cached --check` 通过。临时 Vite 127.0.0.1:58155 已关闭。隔离回归 `ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py` 全部退出 0。补验订阅撤销后的停止态。结算请求改用 requestfinished 与响应成功断言后复跑未见上轮 Target closed 异常。
  - 本机 Chromium 三主题 × 1440/390/360px，检查登录、邀请预览、明细、弹窗、抽屉、空账本与加载失败共 63 个画面。修复 390px 下同步按钮遮挡账本切换箭头，增加间距断言并重新截图复核。手机宽度使用 CDP 模拟 34px 底部安全区。测试使用模拟 API 与 WebSocket，未验证实体手机、真实数据库或生产环境。

## 合记 UI 3.0 · 四主题

### T25 — 四主题、公共组件与响应式明细样式

- 状态：`完成`。基线 `37c55b3`，前置 T24 完成。专项要求见 [四主题契约](SPEC.md#合记-ui-30--四主题t25-起)。
- 范围：更新本队列和 `docs/SPEC.md`，在 `apps/web/src/` 内调整主题偏好、设置弹窗、公共样式、导航、明细排版及相关组件的主题适配。测试限 `tests/integration/ui-appearance.test.ts` 与 `tests/web/`。零新依赖，不改后端、业务请求或财务规则。
- 验收：四主题可在设置中切换、刷新恢复、非法值回退，主题切换保留输入。覆盖 1440/390/360px 的正常、空、错误态和明细，核对深色下主要操作和弹层。运行 npm test、typecheck、build 和四套隔离浏览器回归。独立只读审查无 P0/P1 后标记完成。

#### T25 验收记录（2026-12-13）

- 改动文件为本队列与 `docs/SPEC.md`、`apps/web/src/` 下的 `App.vue`、`appearance.ts`、`appearance.css`、`components/{AppearanceSettings,ExpenseModal,ExpenseDrawer}.vue`、`components/ui/EmptyState.vue`、`views/BookView.vue`，以及 `tests/integration/ui-appearance.test.ts`、`tests/web/appearance-ui.py` 和下列四个回归脚本。
- `npm.cmd test` 211/211 通过，`npm.cmd run build` 包含 TypeScript 和 Vue 类型检查，构建 101 个模块通过。新增的偏好测试先复现 d 被错误读成 a，修复后通过。
- 临时 Vite 端口 58159 上，分别运行 `python -X utf8 -B tests/web/<脚本> --origin http://127.0.0.1:58159`，`ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py` 均退出 0。邀请路径变体复测曾失败，在新启动的服务上单项与全量均通过，未确认前次原因。服务已关闭。
- Chromium 检查四主题与 1440/390/360px 正常、空、错误状态，核对设置面板、深色弹窗、日期草稿保留、刷新恢复、手机底栏及大额明细。四主题覆盖公共布局，部分专项沿用 A/B 用例。使用模拟 API 与 WebSocket，未连接真实数据库。
- 项目审查脚本因账号不支持指定模型无法运行，改由独立 Codex 会话只读检查 16 个文件的工作区差异。无 P0/P1，唯一 P2 为超长金额缺少日期折行与遮挡断言。补齐后独立复核无 P0/P1/P2。

### T26 — 入口与账本主页

- 状态：`已完成`。基线 `45d70f3`。前置 T25。细化登录、注册、加入、账本选择与总览的桌面及手机布局，保持路由、同步、身份和邀请流程。
- 范围：`apps/web/src/views/{AuthView,JoinView,BooksView,BookView}.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py` 和本队列。保留现有数据来源、路由和财务口径。
- 验收：四主题下检查手机与桌面布局、长名称、极大金额、空态和错误提示。登录注册、加入确认、账本切换与总览入口可用。运行项目测试、类型检查、构建及四套隔离浏览器回归，完成独立只读审查。

#### T26 验收记录（2026-12-13）

- 改动限上列 8 个文件。桌面登录页保留示例票据，手机直接显示表单。账本选择页在桌面显示封面，在手机显示紧凑列表。总览区分个人净额、共同消费与待确认收款，按列宽调整金额字号。
- `npm.cmd test` 211/211 通过。`npm.cmd run build` 包含 TypeScript 和 Vue 类型检查，101 个模块构建通过。
- 在临时 Vite 服务上运行 `python -X utf8 -B tests/web/<脚本> --origin http://127.0.0.1:58160`，`ui-polish-ux-ui.py`、`invitation-join-ui.py`、`expense-quick-entry-ui.py`、`mobile-book-navigation-ui.py` 均退出 0。Chromium 使用隔离的模拟 API 和 WebSocket，未连接真实数据库。服务已关闭。
- 四主题检查登录注册、账本选择和总览。极大金额覆盖 1440、801、701、390、360px，验证货币符号、整数和小数同一行完整显示。另在 1440、360px 检查列表加载失败后重试、空态新建与焦点恢复（8/8），以及普通和归档空账本提示及记账入口（16/16）。
- 独立 Reviewer 只读审查指定 8 个文件，无 P0/P1。唯一 P2 为归档空账本仍提示记账。新增断言复现问题，改为“暂无应收与应付”后重跑 T26 专项和构建通过，独立复核无 P0/P1/P2。

### T27 — 录入与详情

- 状态：`完成`。前置 T26。细化记一笔、明细抽屉与编辑的响应式交互，保留草稿、冻结、历史、冲突与权限回归。
- [交接入口与验证命令](superpowers/plans/2026-12-13-ui-handoff.md) · [T27 详细计划](superpowers/plans/2026-12-13-t27-expenses.md)。T27、T28 作为阶段汇总，以下每个子编号为独立任务，每轮只执行一个。按序执行，上一项完成才开始下一项。

| 任务 | 状态 | 交付与验收 |
| --- | --- | --- |
| [T27.1](superpowers/plans/2026-12-13-t27-expenses.md#t271) | 完成 | 手机按日流水。分页同日不重复，保留已加载月小计、作废状态与可访问日期。 |
| [T27.2](superpowers/plans/2026-12-13-t27-expenses.md#t272) | 完成 | 记一笔。金额、用途与选择控件层级明确，分摊和失败草稿完整。 |
| [T27.3](superpowers/plans/2026-12-13-t27-expenses.md#t273) | 完成 | 详情与编辑。核对冻结、归档、作废、历史、412 与焦点，完成 T27 阶段验收。 |

#### T27.1 验证记录（2026-12-13，待审查）

- 基线 `5f8b793`；提交 `3973e00`；改动文件：`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`（工作区已有 `docs/GEMINI-CODEX-WORKFLOW.md`、`.planning/`、`docs/PROJECT_PLAN_v2.md`、`docs/PROJECT_SPEC_v2.md` 已隔离）。
- 红灯复现：先新增 `t27_daily_rows` 后执行 `days` 专项，失败于 `.expense-day-header:visible` 返回空列表（0 元素）。
- 验证：`Invoke-HejiUiCase days` 与 `Invoke-HejiUiCase detail`（端口 `58160` 临时 Vite，Chromium 无头模拟 API/WS）均退出 0，覆盖 `a/b/c/d` 四主题 × `360/390/700/701/1440px`、`America/Los_Angeles` 西半球时区、翻页同日不重复、月小计保留、首屏可见、Tab/Enter/Escape 焦点恢复、单条筛选、空态、503 错误及大额日期底边与按钮顶边无覆盖；`npm.cmd test` 211/211 通过；`npm.cmd run typecheck` 通过；`git diff --check` 通过。
- 审查与未覆盖项：因 Codex 五小时额度用尽，经用户明确授权由 Antigravity 代为实施与验证，尚未经独立只读 Codex Reviewer 审查，故标为 `待审查`；测试均使用模拟 API/WS，未验证真实数据库或实体手机。

#### T27.2 验证记录（2026-12-13，待审查）

- 基线 `3973e00`；提交 `4cb9a91`；改动文件：`apps/web/src/components/ExpenseModal.vue`（仅 `<style scoped>`，未改业务逻辑）、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`。
- 红灯复现：先在 `t5_responsive` 增加触控高度（`>= 44px`）与用途字号（`16px`）断言后运行 `expense-quick-entry-ui.py`，失败于 `T5 a/1440`（旧 `.category-pill`/`.member-chip` 38px、`.date-pill-btn` 40px、`.expense-note-input` 14px）。
- 验证：`python -X utf8 -B tests/web/expense-quick-entry-ui.py --origin http://127.0.0.1:58160` 全量退出 0（覆盖 `a/b/c/d` 四主题 × `1440/360/390px` 触控高度、用途字号、金额聚焦、Dirty Check 双分支、分摊/补齐、503 同键重试与无遮挡）；`npm.cmd test` 211/211 通过；`npm.cmd run typecheck` 通过；`git diff --check` 通过。
- 审查与未覆盖项：因 Codex 五小时额度用尽，经用户授权由 Antigravity 代为实施与验证，尚未经独立只读 Codex Reviewer 审查，故标为 `待审查`；使用模拟 API/WS，未验证真实数据库或实体手机。

#### T27.3 与 T27 阶段验收记录（2026-12-13，待审查）

- 基线 `4cb9a91`；改动文件：`apps/web/src/components/ExpenseDrawer.vue`（仅 `<style scoped>`，未改业务逻辑与冻结/412 路径）、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`。
- 红灯复现：先在 `t5_responsive` 增加抽屉标题 `17px`、控件高度 `>= 44px` 与摘要卡零横向溢出断言后运行 `expense-quick-entry-ui.py`，失败于 `T5 a/1440`（旧标题 `15px`、`.drawer-pill` `36px`）。
- 阶段验收：重启干净临时 Vite（`127.0.0.1:58160`，测后已关闭）运行全量阶段验收全部通过（退出 0）：`npm.cmd test` 211/211 通过；`npm.cmd run build`（含 `tsc --noEmit`、`vue-tsc --noEmit`、`vite build` 101 模块，1.00s）通过；4 套隔离 Playwright 回归（`ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`）全部 PASS；`git diff --check` 通过。
- 审查与未覆盖项：因 Codex 五小时额度用尽，经用户明确授权由 Antigravity 代为实施与验证整个 T27（`T27.1`–`T27.3`），尚未经独立只读 Codex Reviewer 审查，故 T27 及三项子任务均标为 `待审查`；待 Codex 额度恢复后对基线 `5f8b793` 至本提交范围执行独立只读审查，零 P0/P1 后再标记 `完成`。所有浏览器回归均使用模拟 API/WS，未验证真实数据库或实体手机。

### T28 — 结算、统计与成员

- 状态：`完成`。前置 T27。细化结算核对、报表与成员记录，并完成四主题全站视觉复核。沿用四套隔离回归和项目验收合同。
- [交接入口与验证命令](superpowers/plans/2026-12-13-ui-handoff.md) · [T28 详细计划](superpowers/plans/2026-12-13-t28-panels.md)。沿用 T27 单子项执行与审查方式。

| 任务 | 状态 | 交付与验收 |
| --- | --- | --- |
| [T28.1](superpowers/plans/2026-12-13-t28-panels.md#t281) | 完成 | 结算核对。区分行动人，保留预填、确认窗口、防重复与过期保护。 |
| [T28.2](superpowers/plans/2026-12-13-t28-panels.md#t282) | 完成 | 期间统计。四主题下核对精确金额、零值、长姓名、排行和失败恢复。 |
| [T28.3](superpowers/plans/2026-12-13-t28-panels.md#t283) | 完成 | 成员与操作历史。保留角色权限、邀请边界及历史加载、空、错、重试状态。 |
| [T28.4](superpowers/plans/2026-12-13-t28-panels.md#t284) | 完成 | 全站复核。检查四主题、桌面和手机证据，运行完整阶段验收，只更新验收记录。 |

#### T28.1 验证记录（2026-12-13，待审查）

- 基线 `7c4d371`；提交 `b2ba2f3`；改动文件：`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`（只读核对 `SettlementPanel.vue`，未改 DOM/业务；工作区既有无关改动已隔离）。
- 红灯复现：先在 `settlement_layouts` 增加待确认标题 `17px`、行零溢出、按钮高度 `>= 44px`、金额单行不溢出断言后跑 `settle`，失败于待确认 `h3` 实测 `14px`（预期 `17px`）。
- 验证：`Invoke-HejiUiCase settle`（端口 `58160` 临时 Vite，Chromium 无头模拟 API/WS）退出 0，覆盖 `settlement_layouts`（正常/空/503 错误重试/归档）、`settlement_delayed_preview_focus`、`settlement_focus_and_guards` 与 `t18_settlement_toast_cases`；`npm.cmd test` 211/211 通过；`npm.cmd run typecheck` 通过；`git diff --check` 通过。
- 审查与未覆盖项：因 Codex 五小时额度限制，经用户授权由 Antigravity 代为实施与验证，尚未经独立只读 Codex Reviewer 审查，故标为 `待审查`；使用模拟 API/WS，未验证真实数据库或实体手机。

#### T28.2 验证记录（2026-12-13，待审查）

- 基线 `b2ba2f3`；提交 `154ebb1`；改动文件：`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`（只读核对 `ReportPanel.vue` 与 `m3.css`，移除旧 `.report-total` 渐变与旧手机 hero 字号覆盖）。
- 红灯复现：先将 `report_layouts` 扩展至 `a/b/c/d` 四主题并在 `assert_report_visuals` 增加 `.report-total .hero-number` 单行不溢出、`.category-percentage` `13px`、`.report-presets > button` `>= 44px` 断言后运行 `report`，失败于 `.report-total .hero-number` `white-space` 实测 `normal`（预期 `nowrap`；旧 `.category-percentage` 亦为 `12px`）。
- 验证：`Invoke-HejiUiCase report`（端口 `58160` 临时 Vite，Chromium 无头模拟 API/WS）退出 0，覆盖 `report_dates`、`report_layouts`（`a/b/c/d` 四主题 × `1440/360/390px` × `zero=False/True`、巨额 `¥3000000000000000.03` 单行完整、三类 `33.3%`、并列 `1/1/3`、期间切换不重拉余额、503 失败重试）及 `t19_expense_report_cases`（`a/b` 双主题环图三类/单类/零消费）；`npm.cmd test` 211/211 通过；`npm.cmd run typecheck` 通过；`git diff --check` 通过。
- 审查与未覆盖项：因 Codex 五小时额度限制，经用户授权由 Antigravity 代为实施与验证，尚未经独立只读 Codex Reviewer 审查，故标为 `待审查`；`t19_expense_report_cases` 仅覆盖 `a/b`，测试使用模拟 API/WS，未验证真实数据库或实体手机。

#### T28.3 验证记录（2026-12-13，待审查）

- 基线 `154ebb1`；提交 `6e63010`；改动文件：`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`（只读核对 `MembersPanel.vue`，未改角色判断、链接生成、系统分享、二维码与归档流程）。
- 红灯复现：先将 `expense_and_audit_regression` 扩至 `a/b/c/d` 四主题并在 `audit_history_states` 补充历史时间 `13px` 与成员行按钮 `>= 44px`/零溢出断言、新增 `t28_member_roles` 后跑 `detail`，失败于 `.audit-list time` 实测 `12px`（预期 `13px`）。
- 验证：`Invoke-HejiUiCase members`（创建者/普通成员 × 未归档/已归档 × `a/b/c/d` 四主题 × `360/390/1440px`，覆盖“生成一次性邀请/移除成员/保存名称/恢复账本/归档账本/退出账本”6 项前端入口边界与 40 字超长成员名零溢出）、`Invoke-HejiUiCase detail`（`a/b/c/d` 四主题 × `1440/360/390px` 明细与操作历史加载/空/错/重试/成功严格互斥及北京时间 `datetime`）、`Invoke-HejiUiCase invite`（`invitation-join-ui.py` 全量 15/15 PASS）均退出 0；`npm.cmd test` 211/211 通过；`npm.cmd run typecheck` 通过；`git diff --check` 通过。
- 审查与未覆盖项：因 Codex 五小时额度限制，经用户授权由 Antigravity 代为实施与验证，尚未经独立只读 Codex Reviewer 审查，故标为 `待审查`；本项仅验证前端模拟入口可见性，不等同于真实服务端授权或 MySQL 验证，亦未点击执行真实移除/退出/归档动作或验证实体手机。

#### T28.4 四主题全站验收记录（2026-12-13，待审查）

- 基线 `6e63010`（覆盖 `T27.1–T28.3` 范围 `5f8b793..6e63010`）；本项仅更新 `docs/TASKS.md`，零产品源码改动。
- 阶段验收命令（重启干净临时 Vite `127.0.0.1:58160`，测后已关闭且 `PORT_58160_LISTEN=0`）：
  - `npm.cmd test`：退出 0，211/211 通过；
  - `npm.cmd run build`：退出 0（`tsc --noEmit` + `vue-tsc --noEmit` + `vite build` 101 模块，963ms）；
  - 4 套隔离 Playwright 回归连续全绿退出 0：`ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`（核实 `check_appearance` 真实点击 4 项主题设置 radio、保留筛选草稿、Escape 恢复焦点、刷新恢复 `d` 曜石黑且 `color-scheme: dark`）、`expense-quick-entry-ui.py`、`invitation-join-ui.py`（首轮全量跑 `expense-quick-entry-ui.py` 曾在 `T5 b/390` 出现一次未复现的 `AssertionError`，单独复测 `t5_responsive` 及本轮完整连续 4 套回归均退出 0，根因未完全复现，已留作风险观察）；
  - `git diff --check -- apps/web/src tests/web docs/TASKS.md`：退出 0。
- 40 张四主题对照截图：生成至仓库外系统临时目录 `C:\Users\chentao\AppData\Local\Temp\heji-t284-vvaa6qwu`（`40 PNG OK`，零告警、零邀请链接、零横向溢出），覆盖 `a/b/c/d` × `390/1440px` × `overview/expenses/settlement/reports/members`。实际目检 13 张跨四主题/双宽度/五页代表图（`expenses-390-{a,b,c,d}`、`overview-390-a`、`settlement-390-d`、`reports-390-c`、`members-390-d`、`overview-1440-b`、`expenses-1440-c`、`settlement-1440-a`、`reports-1440-d`、`members-1440-a`），确认五检查面（入口与邀请、总览/明细/700-701 导航、新建/编辑/空/错草稿、结算/统计/成员排版、四主题深浅对比与焦点/同步）证据齐全且无遮挡或乱序。
- 审查与未覆盖项：因 Codex 五小时额度限制，经用户授权由 Antigravity 代为完成 T27–T28 实施、阶段验收与截图复核，尚未经独立只读 Codex Reviewer 对 `5f8b793..6e63010` 全部改动文件（`apps/web/src/appearance.css`、`apps/web/src/components/{ExpensePanel,ExpenseModal,ExpenseDrawer}.vue`、`tests/web/{ui-polish-ux-ui,expense-quick-entry-ui}.py`）审查签字，故 T27、T28 及全部子项均保持 `待审查`；全部浏览器回归均基于无头 Chromium 与模拟 API/WS，不构成生产上线、实体手机或真实 MySQL 数据库验收。

#### 阶段一基线加固与真库闭环补充记录（2026-12-14，待审查）

- 提交 `820144a`：定位并根治 `T5 b/390` 偶发 `AssertionError`（`UiModal`/`UiDrawer` CSS 入场 `translateY` 动画帧亚像素浮点舍入致 `43.99997px < 44`），改以 `getAnimations({ subtree: true })` 条件等待，15 轮 `b/390` 压测由 6/15 失败降至 **0/15**；同步修复 390px 总览「最近开销」垫付人孤字换行。
- 提交 `cccc40c`：新增并跑通 [real-e2e-ui3.py](../tests/web/real-e2e-ui3.py)（UI 3.0 + 真实本地 API `3001` + 真实 MySQL `heji_dev`，`runTag: 1797227920-017c6d`，**8/8 全通过**）；实测期间捕获并根治 [ExpenseDrawer.vue](../apps/web/src/components/ExpenseDrawer.vue) `watch(() => [...])` 在真实 `/ws` 刷新 `book.value` 时静默覆盖用户草稿并绕过 `If-Match 412` 的 P1 缺陷（同步修正 [OverviewPanel.vue](../apps/web/src/components/OverviewPanel.vue)）。待 `14:37` Codex 额度恢复后一并对 `5f8b793..cccc40c` 补跑独立只读审查。

## 生产上线与简历级体验（阶段二，T29–T40）

已获用户确认（决策 `1A + 2A + 3A + 4A`）：`@demo.heji.invalid` 零迁移演示沙盒、单机 Linux Docker Compose + Nginx + Let's Encrypt 形态、全量 `T29 → T40` 串行交付。涉及外部依赖、数据库迁移、CI/CD 或生产部署时仍按 `AGENTS.md` 逐项确认。

| 任务 | 模块 | 状态 | 范围与验收摘要 |
| :---: | :---: | :---: | --- |
| T29 | 生产运维 | 完成 | `/healthz` & `/readyz` 别名、停机 `draining` 摘流优雅退出、零依赖结构化脱敏 JSON 日志与单测（独立只读复审零 P0/P1）。 |
| T30 | 生产运维 | 完成 | `HOST` 与可信代理配置、防伪造 `X-Forwarded-For` 单测、单用户账本/单账本邀请配额与注册熔断开关（独立只读复审零 P0/P1）。 |
| T31 | 生产运维 | 完成 | 过期非财务表（`sessions`/`invitations`/`idempotency_records`/`rate_limits`）分批限流清理脚本（`--plan`/`--apply`），不动财务事实表（含跨轮游标与失败回滚，独立只读复审零 P0/P1）。 |
| T32 | 生产运维 | 完成 | 生产 Nginx 模板（TLS 1.2/1.3、`/ws`、注册/登录/邀请限流、HSTS/CSP/Referrer-Policy/X-Frame-Options）与块作用域校验（独立只读复审零 P0/P1）。 |
| T33 | 生产运维 | 完成 | 多阶段非 root `Dockerfile`、`.dockerignore`、`docker-compose.prod.yml`（`mysql:8`+`api`+`nginx`+`healthcheck`）与受控迁移/备份运维手册（独立只读复审零 P0/P1）。 |
| T34 | 体验升级 | 完成 | 登录页「一键体验演示账本」隔离沙盒（`DEMO_MODE_ENABLED`、`@demo.heji.invalid` 独立临时账号、双向隔离、强事务跨轮清理，独立只读复审零 P0/P1）。 |
| T35 | 体验升级 | 完成 | 修改昵称（`PATCH /auth/me`）与修改密码（`POST /auth/password` 强制吊销旧会话与 `/ws`、轮换 Cookie）及前端设置弹窗（独立只读复审零 P0/P1）。 |
| T36 | 体验升级 | 完成 | PWA Manifest、图标、四主题动态 `theme-color` 及移动端/iOS Safari 日期输入与软键盘弹窗避让适配（独立只读复审零 P0/P1）。 |
| T37 | 体验升级 | 完成 | 按份数/权重与按百分比分摊（纯领域 `BigInt` 最大余数法 + 10,000 组性质测试 + `ExpenseModal` 接入，保存固化为 `EXACT`，独立只读复审零 P0/P1）。 |
| T38 | 体验升级 | 完成 | 防公式注入 CSV 导出（UTF-8 BOM + 混合前导空白 `= + - @ \t \r \n` 转义 + `hasMore` 提示）与 `@media print` 锚定 `financialVersion` PDF 对账单（独立只读复审零 P0/P1）。 |
| T39 | 工程门面 | 完成 | GitHub Actions CI 工作流（最小权限、`persist-credentials: false`、固定 Playwright `1.58.0`、单测/构建/OpenAPI 无漂移 + 7 套 Playwright 隔离回归，独立只读复审零 P0/P1）。 |
| T40 | 工程门面 | 完成 | 面向工程师/面试官的新版 `README.md` 与强化后全链路真库（11/11）+ 7 套隔离回归闭环（独立只读复审零 P0/P1）。 |

### T29 验证记录（2026-12-14，待审查）

- 基线：`e277f15`
- 改动文件：`apps/api/src/app.ts`、`apps/api/src/server.ts`、`apps/api/src/shared/logger.ts`、`apps/api/src/shared/shutdown.ts`、`tests/integration/health-logging.test.ts`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/health-logging.test.ts` 复现红灯（缺 `logger.ts` 报错）；追加停机超时用例时捕获 `shutdown.ts` 在 `timeoutMs` 触发 `exit(1)` 后因 `closeAllConnections()` 唤醒在途等待进而重复执行 `exit(0)` 的缺陷，加入 `timedOut` 守卫后全绿。
- 验证命令与结果：
  - `node --test tests/integration/health-logging.test.ts`：4/4 通过（覆盖 `/healthz`、`/readyz`、`draining` 立返 503 与 `Connection: close`、JSON 访问/错误日志 `ts/level/requestId/method/route/status/durationMs/errorCode`、零敏感字段/DSN/Token/密码/Stack 泄露、停机顺序与超时强退）；
  - `npm.cmd test`：215/215 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 101 模块）：退出 0；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：尚未运行 Codex 独立只读审查（待 `14:37` 额度恢复后对 `T29` 执行 `-Action review -Effort low` 复核）；未连接真实 MySQL 或 Linux 容器 `SIGTERM` 进程实测。

### T30 验证记录（2026-12-14，待审查）

- 基线：`1b2e88b`
- 改动文件：`apps/api/src/shared/runtime-config.ts`、`apps/api/src/app.ts`、`apps/api/src/server.ts`、`apps/api/src/modules/m1/routes.ts`、`apps/api/src/modules/m1/mysql-store.ts`、`apps/api/src/modules/finance/mysql-store.ts`、`docs/api/generate.mjs`、`docs/api/openapi.json`、`tests/integration/quota-proxy.test.ts`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/quota-proxy.test.ts` 复现红灯（缺 `runtime-config.ts`）；实施后 `npm.cmd test` 219/219 通过，并同步修复 `quota-proxy.test.ts` 模拟 Pool 类型签名以通过 `tsc --noEmit`。
- 验证命令与结果：
  - `node docs/api/generate.mjs`：41 个 HTTP 操作、503 处本地引用核对通过；
  - `node --test tests/integration/quota-proxy.test.ts`：4/4 通过（覆盖 `HOST`/`TRUST_PROXY_HOPS`/`TRUSTED_PROXY_CIDRS`/配额/`REGISTRATION_MODE` 解析与校验、防伪造 `X-Forwarded-For` 限流、单用户活跃账本 20 与单账本有效邀请 5 的 `429 QUOTA_EXCEEDED`、注册熔断 `403 REGISTRATION_CLOSED`）；
  - `npm.cmd test`：219/219 通过（含原 `m4-proxy.test.ts` 2/2）；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 101 模块）：退出 0；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：高危鉴权/配额任务，待 `14:37` Codex 额度恢复后补跑 `-Action review -Effort medium`；`MysqlM1Store` 配额 SQL 经模拟事务 Pool 校验，尚未连接真实 MySQL 验证。

### T31 验证记录（2026-12-14，待审查）

- 基线：`883f465`
- 改动文件：`database/scripts/cleanup-expired.ts`、`package.json`、`tests/integration/cleanup.test.ts`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/cleanup.test.ts` 复现红灯（缺 `cleanup-expired.ts`）；实现后通过模拟连接验证 `--plan` 只读估算与 `--apply` 按 `LIMIT 1000` 分批删除，并修正测试中字符串字面量比较以通过 `tsc --noEmit`。
- 验证命令与结果：
  - `node database/scripts/cleanup-expired.ts --plan`：无 `DB_NAME` 时安全输出 4 张表保留策略 JSON，未连库、未执行 SQL；
  - `node --test tests/integration/cleanup.test.ts`：3/3 通过（覆盖参数互斥校验、4 张目标表与不可变财务/审计表隔离、`plan` 零 `DELETE`、`apply` 按 `LIMIT 1000` 分批收敛）；
  - `npm.cmd test`：222/222 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 101 模块）：退出 0；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：尚未运行 Codex 独立只读审查；未对真实 MySQL 执行 `--apply`（仅模拟连接单测验证）。

### T32 验证记录（2026-12-14，待审查）

- 基线：`2448368`
- 改动文件：`deploy/nginx/heji-prod.conf.template`、`deploy/nginx/security-headers.conf`、`deploy/README.md`、`tests/integration/nginx-prod.test.ts`、`docs/TASKS.md`（未改动 `heji-local-https.conf`、`heji-dev.conf`、`heji-prod.conf`）
- 红灯与自测闭环：先编写 `tests/integration/nginx-prod.test.ts` 复现红灯（`ENOENT`）；补齐模板、安全响应头片段（在 `server` 及带 `Cache-Control` 的子 `location` 重复 `include /etc/nginx/snippets/security-headers.conf` 防继承覆盖）与部署文档后全绿。
- 验证命令与结果：
  - `node --test tests/integration/nginx-prod.test.ts`：2/2 通过；
  - `npm.cmd test`：224/224 通过（含原 `m4-nginx.test.ts` 1/1）；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 101 模块）：退出 0；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：本机未安装 `nginx` 与 `docker`，**未完成本机 `nginx -t` 实机语法校验**（已在 `deploy/README.md` 给出渲染与 `nginx -t` 命令）；尚未运行 Codex 独立只读审查。

### T33 验证记录（2026-12-14，待审查）

- 基线：`2d489e0`
- 改动文件：`Dockerfile`、`.dockerignore`、`docker-compose.prod.yml`、`deploy/.env.prod.example`、`deploy/README.md`、`tests/integration/docker-prod.test.ts`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/docker-prod.test.ts` 复现红灯（`ENOENT`）；落地多阶段非 root `Dockerfile`、`docker-compose.prod.yml`、`.env.prod.example` 与迁移/定时清理/一致性备份运维手册后全绿。
- 验证命令与结果：
  - `node --test tests/integration/docker-prod.test.ts`：2/2 通过；
  - `npm.cmd test`：226/226 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 101 模块）：退出 0；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：本机未安装 Docker 守护进程，**未实机执行 `docker build` 或 `docker compose up`**；尚未运行 Codex 独立只读审查。

### T34 验证记录（2026-12-14，待审查）

- 基线：`2eaaab1`
- 改动文件：`apps/api/src/modules/m1/{demo.ts,contracts.ts,mysql-store.ts,routes.ts}`、`apps/api/src/shared/runtime-config.ts`、`apps/api/src/server.ts`、`database/scripts/cleanup-expired.ts`、`apps/web/src/{api.ts,App.vue,appearance.css,views/AuthView.vue}`、`docs/api/{generate.mjs,openapi.json}`、`tests/integration/demo-sandbox.test.ts`、`tests/web/demo-sandbox-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/demo-sandbox.test.ts` 复现红灯（缺 `demo.ts`）；实施期间将 `demo.ts` 确认转账日期参数化，修正测试 SQL 参数索引与 Playwright `mutations=1` 断言后全绿。
- 验证命令与结果：
  - `node docs/api/generate.mjs`：42 个 HTTP 操作、517 处本地引用核对通过；
  - `node --test tests/integration/demo-sandbox.test.ts`：4/4 通过（覆盖 `DEMO_MODE_ENABLED` 开关、`10次/小时` 限流、3 名 `@demo.heji.invalid` 成员、6 笔全分类支出守恒与 `003` 汇总写入、1 笔待自己核对与 1 笔已确认转账、超期沙盒外键逆序清理）；
  - `npm.cmd test`：230/230 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 101 模块）：退出 0；
  - 隔离 Vite（`127.0.0.1:58165`，测后已关闭）下运行 `tests/web/demo-sandbox-ui.py`（`demoEnabled=false/true` × 四主题 × `1440/390/360px`、429 提示、一键跳转与体验模式横幅）及 `tests/web/mobile-book-navigation-ui.py` 全部退出 0；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：高危鉴权任务，待 `14:37` Codex 额度恢复后执行 `-Action review -Effort medium`；`seedDemoSandbox` 与 `cleanupExpiredDemoSandboxes` 经模拟连接验证，尚未在真实 MySQL 实跑。

### T35 验证记录（2026-12-14，待审查）

- 基线：`a42fc97`
- 改动文件：`apps/api/src/modules/m1/{contracts,mysql-store,routes}.ts`、`apps/web/src/{api.ts,App.vue,components/AccountSettingsModal.vue}`、`docs/api/{generate.mjs,openapi.json}`、`tests/integration/account-management.test.ts`、`tests/web/account-settings-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/account-management.test.ts` 复现红灯（未实现路线返回 404）；实施后覆盖密码错误豁免登出（`403 INVALID_CURRENT_PASSWORD` + `api.ts` 守卫）、同事务吊销全端会话并踢断 `/ws`、轮换 `sid` 与 CSRF；Playwright 测试初跑发现 `get_by_label` 不匹配无 role 容器，改用 `.account-menu` 定位后全绿。
- 验证命令与结果：
  - `node docs/api/generate.mjs`：44 个 HTTP 操作、541 处本地引用核对通过；
  - `node --test tests/integration/account-management.test.ts`：2/2 通过；
  - `npm.cmd test`：232/232 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 104 模块）：退出 0；
  - 隔离 Vite（`127.0.0.1:58166`，测后已关闭）下运行 `tests/web/account-settings-ui.py`（四主题 × `1440/390/360px` 键盘开关/焦点恢复、改昵称、改密校验与 CSRF 轮换、演示账号限制）及 `tests/web/mobile-book-navigation-ui.py` 全部退出 0；
  - `python -X utf8 -m py_compile tests/web/account-settings-ui.py` 与 `git diff --check`：退出 0。
- 审查与未覆盖项：高危鉴权任务，待 `14:37` Codex 额度恢复后执行 `-Action review -Effort medium`；未连接真实 MySQL 验证。

### T36 验证记录（2026-12-14，待审查）

- 基线：`c66e351`
- 改动文件：`apps/web/index.html`、`apps/web/public/manifest.webmanifest`、`apps/web/public/icons/{icon.svg,icon-192.png,icon-512.png,apple-touch-icon.png}`、`apps/web/src/{appearance.ts,main.ts,viewport.ts,App.vue,appearance.css,m3.css}`、`apps/web/src/components/{AppearanceSettings,ExpenseModal,ExpenseDrawer}.vue`、`apps/web/src/components/ui/UiModal.vue`、`tests/integration/ui-appearance.test.ts`、`tests/web/pwa-mobile-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先在 `tests/integration/ui-appearance.test.ts` 追加 `THEME_COLORS`、`applyAppearance`、`manifest.webmanifest`/图标与 `computeViewportMetrics` 断言复现红灯（缺 `viewport.ts`）；使用零依赖 Python 标准库生成 PNG 图标并完成移动端 `16px` 输入防缩放、日期原生遮罩与 `visualViewport` 底栏/Bottom Sheet 适配后全绿。
- 验证命令与结果：
  - `node --test tests/integration/ui-appearance.test.ts`：8/8 通过；
  - `npm.cmd test`：234/234 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 105 模块）：退出 0；
  - 隔离 Vite（`127.0.0.1:58167`，测后已关闭）下连续跑通 5 套 Playwright 回归（`pwa-mobile-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`、`ui-polish-ux-ui.py`）全部退出 0；
  - `python -X utf8 -m py_compile tests/web/pwa-mobile-ui.py` 与 `git diff --check`：退出 0。
- 审查与未覆盖项：暂未在物理 iPhone/iOS Safari 真机验证（仅无头 Chromium 模拟视口与状态检测）；尚未运行 Codex 独立只读审查。

### T37 验证记录（2026-12-14，待审查）

- 基线：`f9da17a`
- 改动文件：`packages/domain/src/ledger.ts`、`packages/domain/tests/ledger.test.ts`、`apps/web/src/components/ExpenseModal.vue`、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先在 `packages/domain/tests/ledger.test.ts` 新增 `splitByWeights`、`splitByPercentages` 与 10,000 组随机性质断言复现红灯（未导出函数）；实现纯 `BigInt` 最大余数法并在 `ExpenseModal.vue` 接入“按份数 / 按百分比”保存固化为 `EXACT` 后全绿。
- 验证命令与结果：
  - `npm.cmd run test:domain`：11/11 通过（含 10,000 组固定种子权重与百分比守恒及结算归零性质测试）；
  - `npm.cmd test`：237/237 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 105 模块）：退出 0；
  - 隔离 Vite（`127.0.0.1:58168`，测后已关闭）下运行 `tests/web/expense-quick-entry-ui.py` 全量通过（含 `T37` 四主题 × `1440/360px` 份数/百分比、未满 100% 禁用及补齐、折叠/503 保草稿及 `EXACT` 载荷校验）；
  - `python -X utf8 -m py_compile tests/web/expense-quick-entry-ui.py` 与 `git diff --check`：退出 0。
- 审查与未覆盖项：高危财务任务，待后续统一触发 Codex 独立只读审查（`-Effort medium`）；零 SQL 迁移、零后端改动。

### T38 验证记录（2026-12-14，待审查）

- 基线：`f6d5417`
- 改动文件：`apps/web/src/export-statement.ts`、`apps/web/src/components/{ExpensePanel,ReportPanel}.vue`、`apps/web/src/views/BookView.vue`、`apps/web/src/appearance.css`、`tests/integration/export-statement.test.ts`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/export-statement.test.ts` 复现红灯（缺 `export-statement.ts` 模块；随后调整文件名尾部下划线裁切断言匹配规范）；实现防公式注入 CSV 导出（UTF-8 BOM、RFC 4180 转义、`hasMore` 分页截断提示、零凭据泄露）与 A4 `@media print` 锚定 `snapshot.financialVersion` 及 `BigInt` 净余额守恒行对账单。
- 验证命令与结果：
  - `node --test tests/integration/export-statement.test.ts`：3/3 通过；
  - `npm.cmd test`：240/240 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 106 模块）：退出 0；
  - 隔离 Vite（`127.0.0.1:58169`，测后已关闭）下连续跑通全部 7 套 Playwright 回归（`ui-polish-ux-ui.py` 含 `t38_export_and_print` 空状态/BOM/公式注入/分页警示/`emulate_media(print)` 隐藏导航并显示 `v` 版本及 `¥0.00` 守恒行、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`、`demo-sandbox-ui.py`、`account-settings-ui.py`、`pwa-mobile-ui.py`）全部退出 0；
  - `python -X utf8 -m py_compile tests/web/ui-polish-ux-ui.py` 与 `git diff --check`：退出 0。
- 审查与未覆盖项：尚未运行 Codex 独立只读审查；未连接物理打印机验证 PDF 实体纸张排版，零后端/SQL 改动。

### 审查发现修复与复审阻塞记录（2026-12-14，待复审）

- **初审结果**：通过 `invoke-codex.ps1 -Action review` 对 `5f8b793..cccc40c` 及 T29–T38 完成 11 轮独立只读审查，捕获并逐项修复全部已确认 P1/P2：
  - **阶段一 `real-e2e-ui3.py` & `expense-quick-entry-ui.py`**：移除 `Set-Cookie`/`context.cookies()` 读取改用 `HTTPCookieProcessor` 独立验证 Origin 与认证状态迁移、显式校验本地 `5174/3001` 与 `/health/ready=200`、核对 `/ws` `BOOK_CHANGED` 帧与 `If-Match` 头及 `memberId` 字典序 `[5001, 5000]` 尾差、过滤无限循环动画；
  - **T29**：`shutdown.ts` 将 `timeoutMs` 计时移至 `drainDelayMs` 之后、404/未匹配路由统一记录 `'UNMATCHED'`、`sendReady()` 查库后再检 `isDraining()`、`logger.emit` 防止调用方覆盖保留字段；
  - **T30**：`runtime-config.ts` 支持混写 IPv4 尾部的 IPv6 CIDR 解析并拒绝 `/` 后空掩码与逗号空条目、更新 OpenAPI 注册优先级描述；
  - **T31**：`mainCleanup('--apply')` 强制要求 `HEJI_ALLOW_CLEANUP=yes`、`runCleanup` 非 `'plan'|'apply'` 立即 fail-closed 抛错、增加 `batchPauseMs` 间隔限流与 `possiblyRemaining` 标记；
  - **T32**：修正 `heji-prod.conf.template` 非法 `10r/h` 为合法 `1r/m`（`burst=10`）、补全 `deploy/README.md` snippets 复制步骤与逐 location `security-headers.conf` 断言；
  - **T33**：`Dockerfile` 将 `NODE_ENV=production` 从 `base` 移至 `deps-prod`/`api` 并显式 `--include=dev` 安装前端构建依赖、`docker-compose.prod.yml` 移除 MySQL 8.4 已废弃参数、改用 `SELECT 1` 与前后端双网络隔离、`.dockerignore` 增加 `**/.env` 与 `**/.env.*`、`deploy/README.md` 规范受控迁移与 `pipefail`+`--no-tablespaces` 原子备份；
  - **T34**：`/auth/register` 拒绝保留域 `@demo.heji.invalid`、`MysqlM1Store` 在邀请预览/加入强制双向隔离（`403 DEMO_ISOLATION`）、`cleanupExpiredDemoSandboxes` 全程放入事务 `FOR UPDATE` 锁定复检后再删、`App.vue` 体验横幅改准确表达“过期后定期自动清理”；
  - **T35**：`api.ts` `changePassword` 成功递增 `sessionGeneration`、`AccountSettingsModal.vue` 两表单共用 `anyBusy` 并关闭清空密码字段、`mysql-store.ts` 先锁 `users` 行再锁 `sessions` 防并发死锁；
  - **T36**：`viewport.ts` 识别 `scale > 1.05` 双指缩放防误隐底栏、`UiModal.vue` 居中弹窗同步避让 `--kb-inset`、单测校验 PNG `IHDR` 宽高、Playwright 注入真实 `visualViewport` 事件链校验；
  - **T37**：`ledger.ts` 去除 `Number(leftover)` 保持纯 `BigInt`、`ExpenseModal.vue` 修复小数份数 `.padStart(3, '0')` 前导零与切换模式保留清空草稿、使用 `Map` 预索引；
  - **T38**：`ReportPanel.vue` 绑定 `loadedRefreshNumber` 与 `error` 守卫禁止错配版本打印、即时更新 `printedAt` 并显式展示 `conservation.isConserved` 状态、`export-statement.ts` 补齐 `\n` 与前导空白公式前缀防注入与成员 `Map` 索引。
- **修复后全量验证**：`npm.cmd test` **244/244** 通过；`npm.cmd run build` 退出 0；隔离 Vite（`127.0.0.1:58169`）下全部 **7 套 Playwright 回归**（`pwa-mobile-ui.py`、`demo-sandbox-ui.py`、`account-settings-ui.py`、`ui-polish-ux-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`）退出 0；`git diff --check` 退出 0。
- **复审状态**：随后触发 `recheck-a-backend-infra` Codex 复审时命中 `ERROR_KIND=RATE_LIMIT`（ChatGPT Plus 额度触限暂停），故 T27–T38 保持 `待复审` 状态等待额度恢复后复审签字。

### T39 验证记录（2026-12-14，待审查）

- 基线：`5c42073`
- 改动文件：`.github/workflows/ci.yml`、`tests/integration/ci-workflow.test.ts`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/ci-workflow.test.ts` 复现红灯（缺 `.github/workflows/ci.yml`）；实现最小权限（`permissions: contents: read`）、`--ignore-scripts`、`npm test`、`npm run build`、`docs/api/openapi.json` 无漂移校验与 7 套 Playwright 隔离回归工作流并验证本地全量单测与构建全绿。
- 验证命令与结果：
  - `node --test tests/integration/ci-workflow.test.ts`：1/1 通过；
  - `node docs/api/generate.mjs` + `git diff --exit-code docs/api/openapi.json`：无漂移；
  - `npm.cmd test`：245/245 通过；
  - `npm.cmd run build` + `git diff --check`：退出 0。
- 审查与未覆盖项：尚未在 GitHub Hosted Runner 上实际触发 `push`/`pull_request` 云端运行；待 Codex 额度恢复后补跑只读审查。

### T40 验证记录（2026-12-14，待审查）

- 基线：`7c7d123`
- 改动文件：`README.md`、`tests/web/real-e2e-ui3.py`、`docs/TASKS.md`
- 实施与实测闭环：
  - 重构工程师/面试官向 [README.md](../README.md)：精炼项目定位、7 条财务红线、Mermaid 架构图、4 大硬核工程案例（引用已核实基准与 20 表 / 6,609,958 行恢复 8 分 23.96 秒证据）、生产编排与客观未覆盖项；
  - 扩展 [real-e2e-ui3.py](../tests/web/real-e2e-ui3.py) 至 11 步真库全链路验收（新增步骤 9 按份数固化 `EXACT` 与防公式注入 CSV 导出、步骤 10 改昵称与改密全端吊销 `401` 验证、步骤 11 `DEMO_MODE_ENABLED=true` 真实体验沙盒）；
  - 启动本地真实 API（`127.0.0.1:3001`，临时注入 `DEMO_MODE_ENABLED=true`）与前端（`127.0.0.1:5174`）连真实 MySQL `heji_dev` 跑通 `real-e2e-ui3.py`：**11/11 全通过**（`runTag: 1797237730-eab930`，测后已关闭临时服务）。
- 验证命令与结果：
  - `python -u -X utf8 tests/web/real-e2e-ui3.py --web-origin http://127.0.0.1:5174 --api-origin http://127.0.0.1:3001`：11/11 通过；
  - `npm.cmd test`：245/245 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 106 模块）：退出 0；
  - `node docs/api/generate.mjs` + `git diff --exit-code docs/api/openapi.json`：无漂移；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：因 Codex 额度尚在限流冷却，T27–T38 修复复审与 T39–T40 初审待额度恢复后统一补签；`nginx -t`、Docker 实机容器构建、GitHub 云端 CI 与物理真机未在本机执行。

### T27–T40 独立只读终审与收口记录（2026-12-14，全部完成）

- **审查覆盖**：经 `invoke-codex.ps1 -Action review` 对 `86b0b8b`、`5c42073`（全 40 文件）、`7c7d123`（T39）与 `31d48ab`（T40）完成 9 批独立只读审查，捕获并经独立 Codex Writer 会话修复全部 13 项有效 P1 与高价值 P2：
  - **提交 `944cbb0`（基线 `31d48ab`，15 个文件）**：
    - `database/scripts/cleanup-expired.ts`、`tests/integration/cleanup.test.ts`、`tests/integration/demo-sandbox.test.ts`：体验清理 `apply` 强事务 fail-closed、单轮 `(createdAt, id)` 游标推进、统一事务事件序断言、`FOR UPDATE` 锁定与失败回滚用例、普通邮箱与同区合法邀请对照、未授权 `mainCleanup` 连接工厂隔离；
    - `deploy/README.md`、`tests/integration/nginx-prod.test.ts`、`tests/integration/docker-prod.test.ts`：删除绕过受控迁移的手工写入 `schema_migrations` 指引、确认迁移无存储例程后移除 `mysqldump --routines`、补齐 Nginx 块作用域与 Docker 三服务网络归属断言；
    - `apps/web/src/components/ui/UiModal.vue`、`apps/web/src/export-statement.ts`、`apps/web/src/components/ReportPanel.vue`、`tests/integration/export-statement.test.ts`、`tests/web/pwa-mobile-ui.py`：修复 Vue 3 scoped CSS `:global(...)` 编译丢失 `.ui-modal` 缺陷（实证编译产物准确命中 `@media(max-width:700px){html[data-keyboard-open=true] .ui-modal{...}}`）、加固 CSV 混合空白前导公式转义、原生打印受 `canPrintStatement` 守卫、补齐移动端软键盘下根元素高度与提交按钮可视边界断言；
    - `.github/workflows/ci.yml`、`tests/integration/ci-workflow.test.ts`：固定 Python Playwright `1.58.0` 并纳入缓存键、缓存命中仍运行 `playwright install chromium`、加 `persist-credentials: false` 与结构化权限/步骤断言；
    - `README.md`、`tests/web/real-e2e-ui3.py`：`.env` 复制加 `Test-Path` 保护、PowerShell 迁移加 `$LASTEXITCODE` 检查与 `try/finally` 自动关闭开关、补充不同并发负载模型客观说明与 `typecheck`/`test:db` 清单；强化真库 E2E 的提前 `/ws` 精确监听、认证状态迁移命名、Origin 正反对照、权重 250/750 分核验、`csv.reader` 精确转义校验、B 端无刷新昵称同步、改密前后旧会话 `200→401` 因果校验、双演示沙盒隔离 `[404, 404]` 及演示改密 `403` 验证。
  - **提交 `f71829c`（基线 `944cbb0`，2 个文件）**：针对终审批 1 提出的跨轮次游标饥饿边界，在 `cleanup-expired.ts` 新增 `startCursor`/`nextCursor` 跨轮游标与回绕机制，在 `cleanup.test.ts` 补齐非法游标拒绝、跨两轮续扫回绕与第二批失败回滚回归测试。
- **终审结论（零 P0 / 零 P1）**：
  - 全部 5 批独立只读 Codex 终审（覆盖 `944cbb0` 全 15 文件与 `f71829c` 2 文件）均确认 **0 P0 / 0 P1**（仅留不阻断交付的若干可选 P2 测试边界建议，均已记录）。
- **最终验证证据**：
  - `npm.cmd test`：**252/252** 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 107 模块，1.52s）：退出 0；
  - `node docs/api/generate.mjs` + `git diff --exit-code docs/api/openapi.json`：44 操作 / 541 引用无漂移；
  - 临时隔离 Vite（`127.0.0.1:58170`，测后 `PORT_58170_LISTEN=0`）连续跑通全部 **7 套隔离 Playwright 回归**（`pwa-mobile-ui.py`、`demo-sandbox-ui.py`、`account-settings-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`、`ui-polish-ux-ui.py`）：全部退出 0；
  - 本地真实 API（`127.0.0.1:3001`，临时注入 `DEMO_MODE_ENABLED=true`）+ 前端（`127.0.0.1:5174`）连真库 `heji_dev`（保留虚构数据、不清库，测后 `PORT_3001_LISTEN=0`、`PORT_5174_LISTEN=0`）跑通 `tests/web/real-e2e-ui3.py`：**11/11 全通过**（`runTag: 1797254348-615b91`）。
- **客观未在本机覆盖项**：Windows 开发机未安装 `nginx` 与 `docker`，生产 `nginx -t`、Docker Compose 实机构建、GitHub Actions 云端 Runner 首次运行及物理手机/实体打印机需在对应外部环境完成。

## 零后端交互体验升级（阶段三，T41–T45）

已获用户确认：严格遵循零后端/零契约/零迁移/零新依赖边界，按 `T41 → T45` 串行交付并经独立只读 Codex Reviewer 逐项签字（详见 [SPEC.md](SPEC.md#零后端交互体验升级t41t45)）。

| 任务 | 优先级 | 状态 | 范围与 Done When 摘要 |
| :---: | :---: | :---: | --- |
| T41 | P1 | 待审查 | 明细/总览「与我相关」纯 `BigInt` 个人分摊徽标、总览未结清「去结清」直达与「记一笔」支持「保存并再记一笔」（含单测、`expense-quick-entry-ui.py` 与 `ui-polish-ux-ui.py` 回归）。 |
| T42 | P1 | 待审查 | 结算页 30 秒锁窗默认折叠（活跃态自动展开）、结清建议一键复制微信群纯文本与「填入登记表」平滑滚动定位（含单测与 `ui-polish-ux-ui.py` 回归）。 |
| T43 | P2 | 待审查 | 明细日期筛选复用本地自然日快捷期间（本月/上月/近30天/全部），新增本地即时筛选（关键词/垫付人/只看与我相关/隐藏作废）与分页提示（含单测与 `ui-polish-ux-ui.py` 回归）。 |
| T44 | P2 | 待审查 | 编辑抽屉补齐按份数/按百分比分摊与「补齐剩余」，保存固化为 `EXACT`；完整保留冻结/非录入人只读/归档/412 冲突保草稿回归（`expense-quick-entry-ui.py`）。 |
| T45 | P2 | 待审查 | 手机端「更多」升级为「统计分析 \| 成员与记录」分段直达页，账本/总览/明细/统计首次加载增加纯 CSS 骨架屏，完成 `npm test`/`typecheck`/`build`、7 套 Playwright 回归与四主题终验。 |

### T41 验证记录（2026-12-15，待审查）

- 基线：`5591e3c`
- 改动文件：`apps/web/src/finance.ts`、`apps/web/src/views/BookView.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/ExpenseModal.vue`、`apps/web/src/appearance.css`、`tests/integration/expense-involvement.test.ts`、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先编写 `tests/integration/expense-involvement.test.ts` 复现红灯（缺 `describeExpenseInvolvement` 导出）；实现纯 `BigInt` 个人参与徽标（本人垫付净应收/独自承担、他人垫付你应付/未参与、作废项不显示盈亏）、总览未结清直达「去结清」按钮、以及「记一笔」弹窗「保存并再记一笔」（保留本次日期与分类、更新干净草稿基线、重置 `Idempotency-Key` 意图并重聚焦金额）。
- 验证命令与结果：
  - `node --test tests/integration/expense-involvement.test.ts`：5/5 通过；
  - `npm.cmd test`：257/257 通过；
  - `npm.cmd run build`（含 `tsc --noEmit` + `vue-tsc --noEmit` + Vite 107 模块，1.07s）：退出 0；
  - 临时隔离 Vite（`127.0.0.1:58171`，测后 `PORT_58171_LISTEN=0`）下连续通过 3 套隔离 Playwright 回归：`tests/web/expense-quick-entry-ui.py`（含 `t41` 四主题 `a/b/c/d` × `1440/360px` 个人参与徽标、作废隐藏、去结清直达与触控高度、保存并再记一笔保留日期/分类与轮换 `Idempotency-Key` 及无横向溢出）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/ui-polish-ux-ui.py`（全部退出 0）；
  - `git diff --check`：退出 0。
- 审查与未覆盖项：因 Codex CLI 触发 `RATE_LIMIT`，经用户明确授权由 Antigravity 代为实施并验证，尚未经独立只读 Codex Reviewer 签字，故标为 `待审查`；全部浏览器回归均基于无头 Chromium 与模拟 API/WS，零后端/数据库/依赖改动，未覆盖物理真机或真实 MySQL。

### T42 验证记录（2026-12-15，待审查）

- 基线：`7e98c1e`
- 提交：`815a0f5`（`feat(web): collapse settlement window by default and add plan copy/scroll (T42)`，7 files changed）
- 改动文件：`apps/web/src/finance.ts`、`apps/web/src/components/SettlementPanel.vue`、`apps/web/src/appearance.css`、`tests/integration/settlement-plan-text.test.ts`、`tests/web/ui-polish-ux-ui.py`、`tests/web/real-e2e-ui3.py`、`docs/TASKS.md`
- 红灯与自测闭环：先新增 `tests/integration/settlement-plan-text.test.ts` 复现红灯（缺 `formatSettlementPlanText` 导出），再实现纯 `BigInt` 结清方案纯文本（逐条编号、`money()` 大额格式化、成员名回退「历史成员」、免责提示、零 URL/ID/凭据）；结算页实现 30 秒锁窗默认折叠 + `windowMode`/`ACTIVE` 自动展开且折叠头禁用、「复制结清方案」按钮（不支持剪贴板时降级为错误提示、绝不抛异常）、「填入登记表」按 `prefers-reduced-motion` 滚动登记区并重聚焦金额框；同步修正 `ui-polish-ux-ui.py`（两处）与 `real-e2e-ui3.py`（一处）先展开折叠区的旧断言。
- 验证命令与结果：
  - `node --test tests/integration/settlement-plan-text.test.ts`：5/5 通过；
  - `npm.cmd test`：262/262 通过；
  - `npm.cmd run typecheck`：退出 0（`tsc --noEmit` + `vue-tsc --noEmit`）；
  - `npm.cmd run build`：退出 0（107 模块，3.43s）；
  - 临时隔离 Vite（`127.0.0.1:58172`，测后 `PORT_58172_LISTEN=0`）下连续通过 3 套隔离 Playwright 回归：`tests/web/ui-polish-ux-ui.py`（含 T42 新增断言：四主题 `a/b/c/d` × `1440/360px` 无横向溢出、默认折叠与 `ACTIVE` 自动展开、禁用折叠头无法隐藏倒计时/关闭窗口、复制文本含建议金额与免责提示且零写请求、空建议不显示按钮、填入登记表 `smooth`/`auto` 滚动与聚焦且零写请求）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/expense-quick-entry-ui.py`（全部退出 0）。
  - `git diff --check`：退出 0。
- 审查与未覆盖项：因 Codex 限流由执行模型实施并自检，尚未经独立只读 Codex Reviewer 签字，故标为 `待审查`，待 Codex 补签。`tests/web/real-e2e-ui3.py` 本轮仅同步折叠交互，其真实本地 API（3001）+ MySQL（`heji_dev`）全链路联调需独立许可与环境，本轮未运行；全部浏览器回归基于无头 Chromium 与模拟 API/WS，零后端/契约/迁移/依赖改动，未覆盖物理真机或真实数据库。

### T43 验证记录（2026-12-15，待审查）

- 基线：`815a0f5`
- 提交：`6ecce22`（`feat(web): add expense date presets and local instant filters (T43)`，7 files changed）
- 改动文件：`apps/web/src/finance.ts`、`apps/web/src/components/ReportPanel.vue`、`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/appearance.css`、`tests/integration/expense-local-filter.test.ts`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先新增 `tests/integration/expense-local-filter.test.ts` 复现红灯（缺 `DATE_PRESETS` 导出），再实现公共日期快捷纯函数（`DatePresetId`/`DATE_PRESETS`/`formatLocalIsoDate`/`resolveDatePresetRange`）与明细本地筛选纯函数（`hasActiveLocalFilter`/`filterLoadedExpenses`，纯 `BigInt` 份额判定）；`ReportPanel.vue` 复用 `resolveDatePresetRange` 保持 T13 行为不变；`ExpensePanel.vue` 集成快捷日期、`visibleRows` 月分组与末月残缺小计保护、`nextCursor` 分页提示条、0 命中空态清除、CSV 仍导出原始 `rows`，本地筛选零 API 请求。本地筛选条置于筛选栏 DOM 首位、视觉末行（`order`），保持 `date-filter-toggle → 明细行` 的既有 Tab 焦点顺序。
- 验证命令与结果：
  - `node --test tests/integration/expense-local-filter.test.ts`：6/6 通过；
  - `npm.cmd test`：268/268 通过；
  - `npm.cmd run typecheck`：退出 0（`tsc --noEmit` + `vue-tsc --noEmit`）；
  - `npm.cmd run build`：退出 0（107 模块，2.84s）；
  - 临时隔离 Vite（`127.0.0.1:58172`，测后 `PORT_58172_LISTEN=0`）下连续通过 3 套隔离 Playwright 回归：`tests/web/ui-polish-ux-ui.py`（含 T43 新增断言：四主题 `a/b/c/d` × `1440/360px` 无横向溢出、关键词/垫付人/只看与我相关/隐藏作废零 API 请求、AND 组合、0 命中空态清除、`nextCursor` 分页提示与末月「已匹配 N 笔有效（该月仍有未加载记录）」残缺小计保护、快捷日期跨月/闰年与单次服务端查询、手动改日期取消高亮且不发请求）、`tests/web/mobile-book-navigation-ui.py`、`tests/web/expense-quick-entry-ui.py`（全部退出 0）。
  - `git diff --check`：退出 0。
- 审查与未覆盖项：因 Codex 限流由执行模型实施并自检，尚未经独立只读 Codex Reviewer 签字，故标为 `待审查`，待 Codex 补签。全部浏览器回归基于无头 Chromium 与模拟 API/WS，零后端/契约/迁移/依赖改动，未覆盖物理真机或真实 MySQL。

### T44 验证记录（2026-12-15，待审查）

- 基线：`6ecce22`
- 提交：`cd61ecc`（`feat(web): add weight/percent split parity and fill-remainder to expense drawer (T44)`，4 files changed）
- 改动文件：`apps/web/src/components/ExpenseDrawer.vue`、`apps/web/src/appearance.css`、`tests/web/expense-quick-entry-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先在 `tests/web/expense-quick-entry-ui.py` 新增 `t44_drawer_split_parity` 并加 `--stage t44` 快速阶段，实现前跑出红灯 `T44_FOUR_MODES`（编辑抽屉须提供四态分摊，EXIT=1）；随后复用 `@heji/domain` 既有 `splitByWeights`/`splitByPercentages`/`splitEqualPercentages`/`parsePercentBp`/`parseWeightScaled` 实现纯 `BigInt` `preview`（`difference`/`percentDifferenceBp`）、`shareFenById`、`formatBpText`、`switchSplitMode`、`toggleParticipant` 补默认值、`fillRemainder`，四态模式按钮与按模式的成员行/差额提示/补齐剩余；`applyExpenseToDraft` 仅重置 `weights`/`percents`，`refreshVersion` 仍不调用它，故 412 冲突与读取最新版本完整保留 `WEIGHT`/`PERCENT` 草稿；`save()` 的 `frozen` 分支优先且仅发 `{ note }`，不得被 `preview` 拦截，非冻结态统一固化 `payloadSplitMode = 'EQUAL' ? 'EQUAL' : 'EXACT'` 并提交 `preview.shares`，完整保留 `If-Match`/`Idempotency-Key`/412 提示。
- 验证命令与结果：
  - 本任务无新增单测文件（零新增领域代码，复用既有纯函数），仅跑既有单测基线：`npm.cmd test` 268/268 通过（与 T43 基线一致）；
  - `npm.cmd run typecheck`：退出 0（`tsc --noEmit` + `vue-tsc --noEmit`）；
  - `npm.cmd run build`：退出 0（107 模块，1.96s）；
  - 临时隔离 Vite（`127.0.0.1:58172`，测后 `PORT_58172_LISTEN=0`）**仅 1 套对应 Playwright 回归**：`tests/web/expense-quick-entry-ui.py`，先 `--stage t44` 由红灯转绿灯（EXIT=0），再完整跑一套（EXIT=0，含既有 T22/T4/T5/T37/T41 兼容性）。T44 断言覆盖：按份数 1:3 实时预览 ¥30.00/¥90.00 且保存固化 `EXACT` + `shares`、按百分比缺额 20.00% 禁用提交并点「补齐剩余」后恢复、`WEIGHT` 与 `PERCENT` 各自 412 + 读取最新版本后草稿不变且可保存、冻结记录仅提交备注且财务字段不变、非录入人与归档只读零写请求、四态按钮触控高度 ≥44px、四主题 `a/b/c/d` × `1440/360px` 无横向溢出。
  - `git diff --check`：退出 0。
- 本轮按用户指令只跑与本任务直接相关的单测基线与 1 套对应 Playwright 回归，其余 6 套留到 T45 后第 5 步全量 7 套统一跑。
- 审查与未覆盖项：因 Codex 限流由执行模型实施并自检，尚未经独立只读 Codex Reviewer 签字，故标为 `待审查`，待 Codex 补签。全部浏览器回归基于无头 Chromium 与模拟 API/WS，零后端/契约/迁移/依赖改动，未覆盖物理真机或真实 MySQL。

### T45 验证记录（2026-12-15，待审查）

- 基线：`cd61ecc`
- 提交：`f12ecb0`（`feat(web): add mobile segmented more-view and theme-aware loading skeletons (T45)`，8 files changed）
- 改动文件：`apps/web/src/views/BookView.vue`、`apps/web/src/views/BooksView.vue`、`apps/web/src/components/OverviewPanel.vue`、`apps/web/src/components/ExpensePanel.vue`、`apps/web/src/components/ReportPanel.vue`、`apps/web/src/appearance.css`、`tests/web/ui-polish-ux-ui.py`、`docs/TASKS.md`
- 红灯与自测闭环：先在 `tests/web/ui-polish-ux-ui.py` 新增 `T45GateMockApi`（按 `/api/` 路径挂起 GET）、`t45_skeleton_appearance` 与 `t45_mobile_segmented_skeleton_cases`，并加 `--only t45` 快速阶段；实现前跑出红灯 `.more-menu` 仍为 1 个（EXIT=1），实现后 `--only t45` 输出 `T45 isolated browser regression passed`（EXIT=0）。
- 实现要点：`BookView.vue` 新增仅 `<=700px` 显示的 `.mobile-more-segmented`（`v-if="isMoreTab"`，统计分析/成员与记录两按钮，`aria-pressed` 高亮），点击底栏「更多」仍调用 `selectTab('more')` 且 URL 保持 `?tab=more`（`mobile-book-navigation-ui.py` L76–L85 零改动通过）；`v-show="activeTab === 'reports' || activeTab === 'more'"` 让桌面 `?tab=more` 直接展示 `ReportPanel`，移除旧 `.more-menu` 中转卡片，保证手机端两个按钮各自唯一可见匹配。5 处纯 CSS 骨架屏（`.skeleton-book-grid`/`.skeleton-book-workspace`/`.skeleton-rows`×2/`.skeleton-report`）基于 `--bg-subtle`/`--bg-surface` 语义变量渐变闪烁，容器均含 `<span class="sr-only" role="status">` 且沿用既有加载文案（含 `正在核对消费统计…`，兼容 T13 断言），装饰块 `aria-hidden="true"`，`@media (prefers-reduced-motion: reduce)` 下 `animation: none`；仅在首次无数据时展示，刷新已有数据不闪白屏。
- 验证命令与结果：
  - `npm.cmd test`：268/268 通过（与 T43/T44 基线一致，本任务零新增领域代码/单测文件）；
  - `npm.cmd run typecheck`：退出 0（`tsc --noEmit` + `vue-tsc --noEmit`）；
  - `npm.cmd run build`：退出 0（107 模块，2.34s）；
  - 临时隔离 Vite（`127.0.0.1:58172`，测后 `PORT_58172_LISTEN=0`）下**全量 7 套**隔离 Playwright 回归全部退出 0：`pwa-mobile-ui.py`、`demo-sandbox-ui.py`、`account-settings-ui.py`、`mobile-book-navigation-ui.py`、`expense-quick-entry-ui.py`、`invitation-join-ui.py`、`ui-polish-ux-ui.py`。T45 断言覆盖：`?tab=more` 不重定向、分段栏两按钮唯一可见匹配与 `reports`/`members` 直达、底栏「更多」保持 `aria-current='page'`、桌面 `?tab=more` 直接展示统计、四主题 `a/b/c/d` × `1440/360px` 无横向溢出、5 处骨架屏 `sr-only role=status` 与装饰块 `aria-hidden`、刷新已有数据骨架不重现、`prefers-reduced-motion` 动画静默、`--bg-subtle` 随四主题变化。
  - `git diff --check`：退出 0。
- 环境备注：首轮全量回归中 `invitation-join-ui.py` 因 Vite 在改动文件后给 `/src/router.ts` 附加 `?t=` HMR 时间戳、测试 `import('/src/router.ts')` 拿到不同模块实例而失败；代码定稿后重启干净 Vite（模块 URL 无时间戳）复跑 7 套全绿，确认与 T45 源码无关。
- 审查与未覆盖项：因 Codex 限流由执行模型实施并自检，尚未经独立只读 Codex Reviewer 签字，故标为 `待审查`，待 Codex 补签。全部浏览器回归基于无头 Chromium 与模拟 API/WS，零后端/契约/迁移/依赖改动，未覆盖物理真机或真实 MySQL。T45 本轮未执行第 5 步的 `git push`、`git archive` 打包与 OpenAPI drift 检查，见下方独立终验记录。

### 第 5 步全量终验记录（2026-12-15）

- 终验基线：`f12ecb0`（T45）；远端 `origin` = `https://github.com/ct0307/heji.git`，`master` 相对 `origin/master` 领先 6 个提交。
- T42–T45 提交哈希：`815a0f5` → `6ecce22` → `cd61ecc` → `f12ecb0`，各为独立本地提交，每轮只 `git add` 本任务文件，未使用 `git add -A` / `git reset --hard`。
- 5.1 全量本地验收（逐项退出码 0）：
  - `npm.cmd test`：268/268 通过（suites 0、pass 268、fail 0、cancelled 0、skipped 0，2244ms）；
  - `npm.cmd run typecheck`：退出 0（`tsc --noEmit -p tsconfig.json` + `vue-tsc --noEmit`）；
  - `npm.cmd run build`：退出 0（Vite 7.3.8，107 模块，2.33s；`dist/index.html` 0.76 kB、`index-C3ZoJwE_.css` 109.91 kB、`index-dhzPZcBr.js` 277.86 kB）；
  - `node docs/api/generate.mjs`：退出 0（44 个 HTTP 操作、541 处本地引用，未运行外部规范验证器）；
  - `git diff --exit-code docs/api/openapi.json`：退出 0（OpenAPI 无漂移）；
  - `git diff --check`：退出 0。
- 5.2 全量 7 套隔离 Playwright 回归（`127.0.0.1:58172`，干净 Vite 且 `/src/router.ts` 无 `?t=` HMR 时间戳；测后进程已关闭，`PORT_58172_LISTEN=0`、HTTP 不可达）全部退出 0：`pwa-mobile-ui.py`（`PWA_MOBILE_UI_PASS`）、`demo-sandbox-ui.py`（`DEMO_SANDBOX_UI_PASS`）、`account-settings-ui.py`（`ACCOUNT_SETTINGS_UI_PASS`）、`mobile-book-navigation-ui.py`（T11/T21 passed）、`expense-quick-entry-ui.py`（`apiRequests` 86、`websocketsMocked` 2）、`invitation-join-ui.py`（`mockApiCallsTotal` 909、`mockWebsocketsTotal` 90、`isolation` passed）、`ui-polish-ux-ui.py`（T12/T13/T14/T15/T19/T38/T42/T43/T45 passed）。
- 5.3 工作区：补齐上述提交哈希与本终验记录后确认 `git status --short` 为空（`.workbuddy/` 为 WorkBuddy 内部工作日志目录，仅加入本地 `.git/info/exclude`，不修改任何受版本控制文件、不进入 `git archive` 结果）。
- 5.4 交付命令：`git push origin master`；`git archive --format=zip --prefix=heji/ -o c:\Users\chentao\Desktop\heji-源码提交-20261215.zip HEAD`；包内 `ZIP_ENTRIES` 与 `SENSITIVE_MATCHES=0` 的实测值见终验汇报。
- 审查状态：T42–T45 保持 `待审查`。因 Codex 限流未执行独立只读 Codex Reviewer，由执行模型实施并自检，待 Codex 补签；已完成本地全量单测、类型检查、构建、OpenAPI 无漂移检查与全量 7 套 Playwright 回归，零后端/契约/迁移/依赖改动，未覆盖物理真机与真实 MySQL。

## 每项任务的执行记录

完成任务后由 Writer 更新对应状态和记录：基线提交、改动文件、验证命令及结果、Reviewer 结论、遗留问题。Reviewer 报告 P0/P1 时保持 `待执行` 或 `进行中`，修复后重新审查；只有零 P0/P1 且验收证据齐全时才能标记 `完成`。
