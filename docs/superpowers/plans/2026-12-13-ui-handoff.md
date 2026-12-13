# 合记 UI 后续实施计划 · 交接入口

> **执行约定**　遵循仓库的单任务 Writer 和独立只读 Reviewer 流程。按下方编号逐项执行。`- [ ]` 表示尚未验证，实际状态以 [任务队列](../../TASKS.md) 为准。无需安装技能。

**目标**　用七个独立可验收的小任务完成按日流水、录入、详情、结算、统计、成员和全站复核。

**架构**　沿用 T25 四套主题、T26 响应式布局和已有 Vue 组件。只让明细列表新增日期分组显示逻辑，其余优先修改现有局部样式。所有测试使用现成的模拟 API 和 WebSocket。

**技术栈**　Vue 3、TypeScript、CSS、Vite、Node.js 24.14+、Python Playwright、PowerShell。编写计划时的产品基线为 `09f785f`，每一项实际基线都从当时 HEAD 读取。

---

## 1. 从这里开始

可直接发送给执行模型的第一条指令：

> 只执行 docs/TASKS.md 的 T27.1。先读 AGENTS.md、docs/SPEC.md 的四主题与验收合同、docs/GOTCHAS.md、docs/GEMINI-CODEX-WORKFLOW.md、docs/superpowers/plans/2026-12-13-ui-handoff.md 和 2026-12-13-t27-expenses.md 中的 T27.1。报告写入范围后先测后改。保留已加载月小计和每行日期的无障碍信息。运行专项检查，独立只读审查后记录证据。若无法验证，写明具体阻塞。完成这一项即停。

后续只替换编号与对应计划名，去掉 T27.1 专属的月小计要求。交接时不必传整段聊天。若只说“继续”，核对队列中首个未完成且前置满足的子项，先恢复进行中的工作。

| 顺序 | 每轮只交付这一项 | 专项入口 | 过关时用户能看到什么 |
|---|---|---|---|
| [T27.1](2026-12-13-t27-expenses.md#t271) | 手机按日流水 | `days` | 同日多笔共用日期，翻页不重复 |
| [T27.2](2026-12-13-t27-expenses.md#t272) | 记一笔 | `quick` | 金额优先、便于点选、失败保留草稿 |
| [T27.3](2026-12-13-t27-expenses.md#t273) | 详情与编辑 | `quick`、`detail`、阶段验收 | 摘要、编辑、历史、危险操作层次分明 |
| [T28.1](2026-12-13-t28-panels.md#t281) | 结算 | `settle` | 一眼分辨该谁核对，预填不付款 |
| [T28.2](2026-12-13-t28-panels.md#t282) | 统计 | `report` | 统计期间、消费总额、明细对齐 |
| [T28.3](2026-12-13-t28-panels.md#t283) | 成员和历史 | `members`、`invite`、`detail` | 成员名单紧凑、时间和历史可读 |
| [T28.4](2026-12-13-t28-panels.md#t284) | 全站验收 | `all`、阶段验收 | 四套主题切换、刷新及跨页一致 |

各编号是 [队列](../../TASKS.md) 中的独立执行单元。父级 T27、T28 只汇总，最后一个子项完成且证据齐全才更新父级。每轮约 15–30 分钟，不含机器等待。变更以对应章节的路径为上限，代码片段放在标明的锚点，合并同名声明，保留未列出的属性。不要用整段文件替换。

## 2. 开工与边界

- [ ] 从项目根目录执行下面的只读检查。在交接记录中写下实际基线、既有改动、当前子项和目标文件。若有同文件既有改动，先核对差异，不能隔离时停止该文件的写入。保护 `.planning/`、`docs/PROJECT_PLAN_v2.md`、`docs/PROJECT_SPEC_v2.md` 和协作流程里的既有改动。
- [ ] 阅读根目录规则、[契约](../../SPEC.md)、[踩坑记录](../../GOTCHAS.md)、[协作流程](../../GEMINI-CODEX-WORKFLOW.md) 和本项对应专项。先说明准备修改的文件和验证方式。恢复中断时先读上次记录与当前差异，已存在的代码不要再插入一次。

```powershell
git status --short
git diff --cached --name-only
$base = git rev-parse HEAD
$base
node --version
python -B -c "from playwright.async_api import async_playwright; print('Playwright OK')"
Test-Path node_modules/vite/bin/vite.js
```

- [ ] 沿用 `apps/web/src/main.ts` 中的加载顺序。公共规则集中在 `appearance.css`，弹窗和抽屉的局部规则在各自 `<style scoped>`。先查看最终生效的选择器，避免堆叠 `!important`。不修改 `m1.css`、`m2.css`、`m3.css`、主题存储和 UI 基础组件。
- [ ] 不动 API、数据库、共享类型、分摊、幂等、授权、路由和窗口状态机。不可从分摊人数反推金额。金额用整数分和现有 `money()` / `AmountText`。付款人可不参与分摊，尾差依固定成员 ID。仅确认后的转账影响余额。
- [ ] 缺依赖时报告名称和失败命令，不自动安装。不跑真实数据库测试、迁移、`tests/m4/m4-preview-stale-ui.py`，不读写凭据，不把邀请链接写入截图、日志或提交。无需启动 API。
- [ ] 视觉基准固定为 a 墨绿账簿、b 云白、c 晴日橙、d 曜石黑。正文沿用系统中文无衬线，金额等宽数字。手机列表主文 17px、辅助 13px，主要点击目标至少 44px。用排版、细分隔线和间距呈现层次。仅选中项与主操作使用强调色，保留状态文字。沿用 `--ink`、`--muted`、`--line`、`--surface`、`--accent`、`--accent-soft`；保持焦点环、暗色原生控件、减少动效和底部安全区。不要新增装饰插画、多层阴影、假搜索或没有实际功能的图标。

## 3. 可复制的验证命令

以下命令只在执行子项时运行。先写对应断言，用当前界面复现旧行为，确认失败原因，再改最少的代码。若目标原本已达标，记录实测值并保留覆盖，不要故意制造失败。

**终端 A**　在根目录启动专用本地 Vite。使用当前已有依赖，浏览器测试从终端 B 运行。

```powershell
Push-Location apps/web
try {
  node ../../node_modules/vite/bin/vite.js --host 127.0.0.1 --port 58160 --strictPort
} finally { Pop-Location }
```

输出应包含 `http://127.0.0.1:58160/`。若端口被占用，换一个空闲高端口，同步修改 B 中的地址。不要停止已有服务。全量验收前在自己启动的终端按 q 回车退出，再启动一次，避免热更新影响路由用例。验收结束关闭自己的服务。

**终端 B**　在仓库根目录复制下面整段。只在本次 PowerShell 会话中定义函数。传入 `days`、`quick`、`detail`、`settle`、`report`、`members`、`invite` 或 `all`。`days` 需要先加入 T27.1 的测试函数，`members` 需要先加入 T28.3 的角色用例。

```powershell
$origin = 'http://127.0.0.1:58160'
function Invoke-HejiUiCase {
  param([Parameter(Mandatory)][ValidateSet('days','quick','detail','settle','report','members','invite','all')][string]$CaseName)
  $scripts = switch ($CaseName) {
    'quick'  { 'expense-quick-entry-ui.py' }
    'invite' { 'invitation-join-ui.py' }
    'all'    { 'ui-polish-ux-ui.py','mobile-book-navigation-ui.py','expense-quick-entry-ui.py','invitation-join-ui.py' }
  }
  if ($scripts) {
    foreach ($file in $scripts) {
      Write-Output "RUN $file"
      python -X utf8 -B "tests/web/$file" --origin $origin
      if ($LASTEXITCODE -ne 0) { throw "回归失败 $file" }
      Write-Output "PASS $file"
    }
    return
  }
  @'
import asyncio, runpy, sys
m = runpy.run_path('tests/web/ui-polish-ux-ui.py')
case, origin = sys.argv[1:]
assert m['urlsplit'](origin).hostname in ('127.0.0.1', 'localhost')
async def run():
    m['expect'].set_options(timeout=m['TIMEOUT'])
    async with m['async_playwright']() as pw:
        b = await pw.chromium.launch(headless=True)
        try:
            if case == 'days':
                await m['t27_daily_rows'](b, origin)
                await m['t19_expense_report_cases'](b, origin)
            elif case == 'detail':
                await m['expense_and_audit_regression'](b, origin, None)
            elif case == 'settle':
                await m['settlement_layouts'](b, origin, None)
                await m['settlement_delayed_preview_focus'](b, origin)
                await m['settlement_focus_and_guards'](b, origin)
                await m['t18_settlement_toast_cases'](b, origin)
            elif case == 'report':
                await m['report_dates'](b, origin)
                await m['report_layouts'](b, origin, None)
                await m['t19_expense_report_cases'](b, origin)
            elif case == 'members':
                await m['t28_member_roles'](b, origin)
            else:
                raise ValueError(case)
        finally:
            await b.close()
asyncio.run(run())
print('PASS', case)
'@ | python -X utf8 -B - $CaseName $origin
  if ($LASTEXITCODE -ne 0) { throw "专项失败 $CaseName" }
}
```

**每个代码子项**　在终端 B 运行本项指定的 `Invoke-HejiUiCase`，再执行下列检查。预期退出码均为 0，测试失败数为 0，类型检查无错误，差异无空白错误。实际测试数量以本轮输出为准，T26 参考值为 211。阶段验收的 build 已含类型检查，避免重复。

```powershell
npm.cmd test
if ($LASTEXITCODE) { throw '项目测试失败' }
npm.cmd run typecheck
if ($LASTEXITCODE) { throw '类型检查失败' }
git diff --check -- apps/web/src tests/web docs/TASKS.md
if ($LASTEXITCODE) { throw '差异检查失败' }
```

**阶段验收**　T27.3、T28.4 运行以下整组，取代该轮重复的专项与项目检查。修复后先重跑失败专项，再完成剩余验证。

```powershell
npm.cmd test
if ($LASTEXITCODE) { throw '项目测试失败' }
npm.cmd run build
if ($LASTEXITCODE) { throw '类型检查或构建失败' }
Invoke-HejiUiCase all
git diff --check -- apps/web/src tests/web docs/TASKS.md
if ($LASTEXITCODE) { throw '差异检查失败' }
```

应看到 `tsc`、`vue-tsc`、Vite 构建成功及四条 `PASS`。若失败，先看首个失败场景、主题、视口、预期与实际。选择器失配先检查可访问名称；横向溢出先量容器、日期、金额的边界；只在某主题失败先核对变量和作用域。不要删除断言、放宽金额精度、用裁切隐藏溢出或把失败归因于环境而不核实。真实 API/数据库与物理手机均未由此验证。

## 4. 每轮收尾与续接

- [ ] 在 [队列](../../TASKS.md) 对应子项记录实际基线、文件、命令、退出码、截图或实测数据、未覆盖项。已验证但尚未审查标为待审查。独立审查前不要宣称完成。
- [ ] 检查 `git status --short`、`git diff --cached --name-only` 和指定路径差异。每节末列出可用的暂存命令，仅在无无关暂存内容且逐文件核实全部属于本轮时运行。再次检查 `git diff --cached --check`、`git diff --cached --stat`、`git diff --cached`。只建立本轮本地检查点，不推送。
- [ ] 按 [协作流程](../../GEMINI-CODEX-WORKFLOW.md) 交给另一只读会话，明确实际基线、目标提交、允许路径和验收证据。按 `.agents/skills/strict-review/SKILL.md` 对照项目契约。P0/P1 修复后再复核，P2 修复或记录原因。审查工具不可用就如实记录待审查，Writer 不代签。
- [ ] 仅在验收齐全且无 P0/P1 时更新队列为完成，记录 Reviewer 结论和对应提交。若仅补验收记录，核对后单独提交该文档。中断时写清已完成步骤、最后一条成功命令、未解决的第一处失败、恢复入口。下一轮从该记录续做，不自动跨项。
