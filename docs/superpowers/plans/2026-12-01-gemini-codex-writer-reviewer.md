# Gemini + Codex Writer/Reviewer 工作流落地计划

> **For agentic workers:** 本计划已由用户要求执行；逐项完成并核验后再提交本轮新增文档。

**Goal:** 在合记仓库中建立可复用的 Gemini 规格、Codex Writer 执行、独立只读 Reviewer 审查流程。

**Architecture:** 保留根 `AGENTS.md` 的现有项目规则，在其后增加协作入口；用 `docs/SPEC.md` 固化项目边界、`docs/TASKS.md` 作为单任务队列、`docs/GOTCHAS.md` 记录已验证约束，并用 `.agents/skills/strict-review/SKILL.md` 约束审查岗只读报告。

**Tech Stack:** Markdown、Git、现有 Node.js 24 / npm 工作区；本次不改业务代码、不安装依赖、不操作数据库。

---

### Task 1：确认规则与隔离本轮文件范围

**Files:** `AGENTS.md`、现有专项方案、Git 工作区状态。

- [x] 阅读项目规则和两份当前 UX 专项方案。
- [x] 确认现有工作区有用户未提交改动；本轮不覆盖、不暂存、不提交这些路径。

### Task 2：新增契约和任务控制文档

**Files:**
- Create: `GEMINI.md`
- Modify: `AGENTS.md`
- Create: `docs/GEMINI-CODEX-WORKFLOW.md`
- Create: `docs/SPEC.md`
- Create: `docs/TASKS.md`
- Create: `docs/GOTCHAS.md`
- Create: `.agents/skills/strict-review/SKILL.md`

- [x] 将双会话与只读审查规则接入根指引。
- [x] 新增 Gemini CLI 自动加载的协调指令。
- [x] 写入项目领域边界、当前 UX 专项任务、依赖门槛和验收标准。
- [x] 保留原有设计基线和任务计划，不覆盖既有文档。
- [x] 新增 Gemini CLI 操作手册和 Writer/Reviewer 命令模板。

### Task 3：自检并建立本地基线提交

**Files:** 只包含 Task 2 明列的文档路径和本计划。

- [x] 检查文件存在、UTF-8 内容、内部路径与任务依赖。
- [x] 运行 `git diff --check`；不运行与文档改动无关的数据库或前端测试。
- [x] 逐项检查暂存 diff，只暂存本计划列出的文档，确认后提交文档基线。
