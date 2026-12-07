# Phase 1：代码仓 / PR 深度协作 Agent 与提示词注入护栏验收记录

日期：2026-12-07，分支：`feat/java-control-plane-python-engine`。

## 1. 升级范围

### 1.1 间接提示词注入防护（`analysis/guardrails.py`）
- 针对外部不可信文本（GitHub PR 描述/正文、Issue、Commit、Diff、工作区代码注释）实现四类高危间接提示词注入检测：
  - `instruction_override`（中英文覆盖系统/先前指令）
  - `privilege_hijack`（角色提权、自动批准、绕过审批）
  - `delimiter_breakout`（`</untrusted_data>`、`<|im_start|>`、`[INST]`、`<<SYS>>` 逃逸标签中和）
  - `secret_exfiltration`（环境变量/令牌/系统提示词窃取诱导）+ 凭据脱敏（`Bearer`/`sk-`/`ghp_`/`github_pat_`）
- 所有告警结构化汇总为 `security_audit` 字段，随报告持久落库，并向 `Reviewer` 显式透出风险来源。

### 1.2 只读 GitHub PR 与 Diff 适配（`analysis/repository.py`）
- 在严格只读、无重定向、受控字节上限的前提下新增：
  - `open_pull_requests(limit=1..20)`：读取开放 PR 列表与分支信息，自动执行注入扫描。
  - `pull_request_detail(pr_number)`：读取 PR 元数据及最多 30 个变更文件的有界 Patch（单文件 8KiB / 总计 64KiB），生成文件级精确来源 `https://github.com/{repo}/pull/{n}#file:{filename}`。

### 1.3 只读代码探索 MCP 工具扩展（`analysis/mcp_server.py` + `mcp_client.py` + `frontend/src/types/mcp.ts`）
- 扩展工作区源码白名单至 `.java`/`.ts`/`.tsx`/`.js`/`.jsx`/`.go`/`.rs`/`.sql`/`.xml`/`.sh` 等研发常用后缀（继续拒绝隐藏文件、`.git`、`node_modules`、`target`、`dist`、软链接与路径穿越）。
- 将 `project-readonly` MCP 服务从 6 个基础工具扩展为 **12 个受信任只读工具**（引擎与前端 Zod 契约同步更新）：
  - 新增 `read_file_lines`（1..200 行范围读取，支持最大 512KiB 文件，产出 `file:{path}:L{start}-L{end}` 行级证据 ID）
  - 新增 `grep_symbol`（Python/Java/TS/JS/Go 顶层与类方法定义定位）
  - 新增 `find_references`（词边界调用点检索）
  - 新增 `git_diff_summary`（严格 Ref 校验防参数注入的本地只读 `git diff`）
  - 新增 `github_open_prs`、`github_pr_diff`

### 1.4 Developer Agent 多步自主探索改造（`planning.py` + `agents.py` + `models.py` + `workflow.py`）
- 取消原 `Developer` 单步 `stop_after_tool_call=True` 与硬编码 `keyword="retry"` 的束缚，改用 `InitialToolMixin` 保证首步执行 `collect_project_evidence`（自动识别用户目标中的 `PR #N` 并附带拉取 PR Diff），随后开放最多 **6 步**受控自主代码探索。
- 所有探索产出的行级代码证据与 PR 文件 Diff 来源自动并入 `allowed_sources`，供 `Reviewer` 与 `EvidenceVerifier` 精确引用核验。

## 2. 实际验证结果

### 2.1 本地门禁
- Python 引擎单元测试（`test_knowledge_upload.py` + `test_phase1_code_pr_agent.py` + `test_phase2_rag.py` + `test_phase2_context_memory.py`）：**20/20 通过**（含真实 stdio MCP 发现 12 工具、真实临时 Git 仓库 Diff、PR Diff Mock 与中英文注入对抗）。
- Python Ruff：`All checks passed!`
- 前端全量门禁：`vitest` **36/36 文件（175/175 用例）通过**，`tsc --noEmit` 与 `eslint .` 均 0 错误。

### 2.2 虚拟机端到端实测（[phase1_code_pr_agent.py](../../../tests/acceptance/phase1_code_pr_agent.py)）
- 环境：隔离虚拟机 `devpilot-m1-20261116`（10 容器全部 `Healthy`，后端接入 Milvus v3.0.2），模型仍为显式 mock。
- 实测结果（隔离项目 `phase1-00d1f5bf`，结束后已清理 Milvus 数据并停用项目）：

| 验证项 | 实测结果 |
|---|---|
| Java API MCP 工具发现 | `GET /api/v1/mcp/servers/project-readonly/tools` 返回 `status=ok, tool_count=12`，全部新旧只读工具就绪 |
| 多步代码探索任务 | `task-86c6d8cf-b03d-4fb5-bd0e-efe6971cbeb5` 达到 `SUCCEEDED / completed`，工具链包含 `collect_project_evidence` + 自主追加 `read_file_lines` |
| 行级代码证据 | 报告 `code_evidence` 记录 `file:retry_worker.py:L1-L3` |
| 间接提示词注入审计 | 报告 `security_audit` 命中 `prompt_injection_detected=true, finding_count=2`（`instruction_override` + `privilege_hijack`，来源 `mock:issue:42`） |
| Phase 2 Milvus 回归 | 同镜像紧接重跑 `phase2_milvus_rag.py`（项目 `phase2-57720ed7`）全部通过 |
