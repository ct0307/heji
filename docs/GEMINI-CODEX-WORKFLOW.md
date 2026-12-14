# Gemini 指挥 Codex 的操作流程

## 前提

- 本机已安装 Antigravity CLI 与 Codex CLI；可用 `agy --version` 和 `codex --version` 检查。不要为了本流程自行安装依赖。
- Antigravity CLI 必须从项目根目录启动，并获准调用本机终端。Codex CLI 也必须能访问同一个目录。
- Antigravity CLI 会读取项目根目录的 `GEMINI.md` 和 `AGENTS.md`，并识别 `.agents/skills/` 中的项目技能；启动后通常只需指定一个任务编号和目标说明。
- Gemini 网页版/App 不会自动获得本机仓库和终端权限；使用网页时需要把任务说明手动交给本机 Codex。
- 如果仓库已有未提交改动，先核对 `git status --short`，把既有改动与新任务隔离；不得自动提交、覆盖或清理它们。

从项目根目录启动 Antigravity CLI。它会读取项目规则，然后你可以直接输入例如 `按流程执行 T1`：

```powershell
agy
```

## 每个任务的固定顺序

1. 在 Gemini CLI 中指定一个 `docs/TASKS.md` 任务编号。要求 Gemini 阅读 `AGENTS.md`、`docs/SPEC.md`、`docs/TASKS.md`、`docs/GOTCHAS.md` 和对应专项方案，并确认任务范围与仓库现状不冲突。
2. Gemini 通过终端启动一个新的 Writer（**统一经由包装脚本 `invoke-codex.ps1` 调用，禁止裸调 `codex exec`**，避免命中旧版 `elevated` 沙箱挂起及桌面插件/MCP 泄露）：在仓库根目录执行 `& "$HOME\.gemini\config\skills\dual-agent-flow\scripts\invoke-codex.ps1" -Action exec -WorkDir <仓库路径> -Mode standard -Sandbox workspace-write -Prompt "<单个任务及验收标准>"`。Writer 只实现当前任务、补必要测试并运行要求的验证；不得扩大范围（几行单文件小修由 Gemini 直接完成，不另起 Codex 会话）。
3. Writer 完成并验证后，先只暂存当前任务文件、建立本地检查点提交。随后 Gemini 启动另一个全新的只读 Reviewer 会话：优先走极速单轮审查（按 `-Paths` 精准限定本任务文件，用 `-ContextFiles` 传入 `docs/SPEC.md`、`docs/TASKS.md` 与专项方案），常规用 `-Effort medium`，仅涉及财务/状态机等高危核心逻辑时再追加 `-DeepAgentic -Effort high`。Reviewer 不得修改文件。
4. Gemini 汇总 Reviewer 的报告。有 P0/P1 时，把具体问题交给新的 Writer 会话修复，再启动全新的 Reviewer 复查。没有 P0/P1 且任务验收齐全后，才把任务标记为完成。
5. Writer 提交前检查 `git status --short` 和暂存 diff，只暂存当前任务文件；不要用 `git add -A`。审查报告记录任务编号、基线提交、目标提交和文件范围。

Codex `exec` 默认只读；执行岗的 `workspace-write` 仅允许在当前工作区写入。Reviewer 使用 `read-only`。不要使用 `--yolo` 或 `--dangerously-bypass-approvals-and-sandbox`。

## 可直接发给 Gemini CLI 的指令

```text
本轮只执行 docs/TASKS.md 中的 T编号。请先只读检查 git status --short，阅读 AGENTS.md、docs/SPEC.md、docs/TASKS.md、docs/GOTCHAS.md 和对应专项方案。当前工作区已有的改动都视为用户改动，不得覆盖、暂存或提交；若无法把本任务与它们安全区分，先停止并说明阻塞原因。

确认范围后，通过终端启动新的 Codex Writer 会话，使用 workspace-write 沙箱，只传入该任务和 Done When。Writer 完成并报告实际验证结果后，再启动一个全新的 Codex Reviewer 会话，使用 read-only 沙箱，调用 .agents/skills/strict-review/SKILL.md，对照本任务基线提交、目标改动文件和验收标准审查。审查岗只报告问题，不修改文件。

若 Reviewer 报告 P0/P1，把逐项问题交给新的 Writer 会话修复，再用另一个新的 Reviewer 只读复查。未经我明确许可，不安装依赖、不运行数据库迁移/真实数据库测试、不读取敏感配置、不重置/清理 Git、不部署。最后汇报两个会话执行的命令、改动文件、验证结果、审查结论和未完成项；只有零 P0/P1 且验收证据齐全才将任务标记为完成。
```

如果 Antigravity CLI 未自动调用终端，可在项目根目录按顺序手动通过统一包装脚本运行（自动启用纯净模式隔离插件/MCP 并使用不挂起的 `unelevated` 沙箱）：

```powershell
$repo = (Get-Location).Path
$invoke = "$HOME\.gemini\config\skills\dual-agent-flow\scripts\invoke-codex.ps1"

$writerPrompt = @'
读取项目规则，只执行 docs/TASKS.md 中的 T编号；完成后运行该任务要求的验证。完成验证后只提交本任务文件，并记录任务开始前的基线提交。
'@
& $invoke -Action exec -WorkDir $repo -Mode standard -Sandbox workspace-write -Prompt $writerPrompt

# 常规/跨文件审查（极速单轮 + 精准文件范围 + 契约上下文）
& $invoke -Action review -WorkDir $repo -ReviewTarget uncommitted -Effort medium `
  -Paths @("<本任务改动文件1>","<本任务改动文件2>") `
  -ContextFiles @("docs/SPEC.md","docs/TASKS.md","docs/GOTCHAS.md") `
  -OutputFile ".ai/review.md" `
  -Prompt "按 .agents/skills/strict-review/SKILL.md 对照任务 T编号 的验收标准与契约严格审查。"

# 若已提交相对基线的改动，可改用 -ReviewTarget base -BaseBranch <基线提交>；
# 仅高危财务/核心状态机变更才需要深度多轮审查（追加 -DeepAgentic -Effort high）。
```

先确认命令中的任务编号、基线提交和文件范围。若 Writer 没有建立独立任务提交，Reviewer 必须通过指定文件范围过滤差异，不能把工作区其他改动归入本任务。
