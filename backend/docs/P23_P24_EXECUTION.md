# P2.3 / P2.4 联合执行记录

2026-11-04。范围为 P2 设计 Task 6–8；沿用 `backend/src/devpilot`、Agno/AgentOS、SQLite 和本地访问令牌＋项目角色。实现与定向验证完成，最终回归结论见文末。不包含 P2.5 的通用 SSE 重连或 P2.6 的真实仓库验收。

## 实施门禁

- [x] 备份当前源码与数据库；确认 `.env` 和现有数据不写入验收。
- [x] writer 一次性消费：动作版本/hash、原生批准、guard、双方当前权限、取消和 worker claim 在同一事务核对；prepared→dispatching 至多一次。
- [x] 固定 GitHub REST POST/GET；受控 writer MCP 不接收模型密钥，分析 MCP 不接收写密钥；响应不明进入 unknown，不自动再次 POST。
- [x] 原生暂停 run 由受控 worker 从原 IDs 继续；claim/租约和 run/attempt 绑定持久化；进程退出后能扫描并安全恢复。
- [x] 等待审批/派发前取消、派发后迟到取消、撤权/过期/竞争和限次只读重试可解释。
- [x] 离线临时 HTTP GitHub 夹具＋真实 MCP/SQLite/进程退出验收；旧库副本兼容，最终回归见文末。
- [x] README、设计状态、交接和长期基准追加进度；明确未做的 P2.5/P2.6 边界。

生产写入默认只允许官方 `api.github.com`，本轮不运行真实写操作；离线 fixture 仅允许显式启动的本机服务和合成凭据。审批预览与发送参数必须完全一致。进程死于 `dispatching` 之后时，任何 worker 都不得自动重发 POST。

## 已交付的执行边界

- `governance/execution.py`：新增 worker claim、短期摘要许可、取消控制和核对结果表；原有 action/guard/operation 继续作权威。许可绑定 task、原生 run、attempt、claim 和截止时间；消费在 SQLite immediate 事务内同时复核角色、令牌、授权版本、快照和取消，更新 consumed/dispatching 并写审计。旧 worker 不能使用替换租约后的许可。
- `mcp_writer.py`、`github_writer.py`、`governance/writer_client.py`：独立 stdio MCP 仅发现 dispatch/reconcile 两个工具；固定创建 Issue 与 GET 验证，禁止重定向。POST 无自动重试；GET 最多两次、等待最多 2 秒。201 后仍以 GET 精确核对仓库、标题、全文及 Issue 编号才记 succeeded。
- `governance/recovery.py/worker.py`：可信 ServiceActor 与用户 Principal 分离；通过数据库 ID 加载原生 pause 后继续。扫描可修复 native approved/guard pending、已落库结果/未完成业务状态，以及拒绝、撤销、到期、资格失效的原生暂停终态。
- `resume/cancel/reconcile` 最小 API 已接入身份和项目角色。申请人才能 resume/cancel；项目审批人可核对但只得到必要动作预览，不获得申请人的完整任务事件。核对成功不受派发后撤权/过期影响，不隐去已存在的远端对象。
- 取消先持久化并撤销未消费资格；若任务被 worker 占用，返回 cancel_requested，并尝试本进程 cooperative cancel，跨进程由工具前校验和恢复扫描兑现。已进入 dispatching 返回 action_in_flight，成功核对后保留 late_cancel。

## 验收场景与证据

`tests/test_mcp_writer.py`、`test_recovery.py`、`test_recovery_api.py`、`test_operation_retry.py` 和 `test_recovery_process.py` 覆盖：伪造许可、错误仓库/hash/attempt、过期/撤销/角色变化、同许可顺序重放和并发消费、旧 worker、取消与消费竞争、迟到取消、未知与重复匹配、限次 GET、真实 stdio 发现/调用、HTTP 权限负例和扫描终态。

真实进程测试由 `tests/p2324_worker.py` 使用 `os._exit` 强制退出，第二个 PID 从同一 SQLite 恢复：

1. 获取许可但 POST 前退出：operation 仍 prepared，租约到期后新 worker 完成一次 POST。
2. HTTP 已创建对象、结果未落库退出：operation 为 dispatching，新 worker 仅 GET 核对，整个场景始终一次 POST。

临时 localhost GitHub 协议服务器是真实 HTTP，但不是 GitHub 远端；报告、令牌和仓库均为合成夹具。未调用付费模型或执行真实 GitHub 写入。P2.6 的真实测试仓库验收不能由上述结果代替。

备份在 `artifacts/p2324-backup/`，包含 `source-before-p2324.zip`、`state-before-p2324.db`；不包含 `.env`。迁移脚本已纳入 ExecutionStore 的增量表/列，副本运行两次，历史 16 表/40 行不变、10 会话/15 运行可读；该历史备份无业务 task 行，不能以此证明真实旧 task 的所有迁移场景。

## 运行与剩余边界

从 `backend/` 执行 `uv run --locked python -m devpilot.governance.worker --once` 单次扫描，或 `--interval 10` 持续扫描。默认不随 Web 服务自动启动 worker。只有用户明确配置可写测试仓库和独立 `GITHUB_WRITE_TOKEN` 后才运行真实写入；既有 `GITHUB_TOKEN` 仍用于只读分析。

自动核对范围为最新一页最多 100 个 Issue；无唯一精确匹配则停在 reconciliation_required，不继续自动轮询、不重发 POST。人工 `reconcile` 可指定正整数 issue_number，仍需全文和仓库匹配。零匹配不代表远端不存在；未实现全仓库分页核对。消费后即使网络尚未发送便退出，也按可能已发送处理，明确牺牲可用性以防重复。

恢复适用于已创建的治理发布 Workflow，不把旧分析任务重新执行伪装成原生断点恢复；已完成的分析报告是只读输入。初始化失败保持失败，需要重新发起明确的新动作，不自动重放未知初始化。长时间 worker 停顿可能超过租约，但失效 worker 的许可不能发送；不宣称跨机器高可用或通用 exactly-once。

P2.5 仍需统一业务 GET/SSE 状态、游标重连和完整审计；P2.6 仍需完整故障矩阵、独立环境及真实仓库场景验收。原生状态和业务 outcome 分开展示；人工核对可以先完成业务结果、原生 run 仍 PAUSED，不能伪造 native COMPLETED。P3/P4 不在本轮范围。

## 最终结论与回归（2026-11-04）

**P2.3/P2.4 当前约定范围完成，P2 整体未完成。** 最终本机完整回归为 **244 passed、1 skipped、1 warning（212.40 秒）**，包含 34 项本批 writer/recovery/API/retry/真实进程用例。跳过项为既有 Windows symlink 测试，警告为 Agno 上游重复 OpenAPI operation ID。无独立环境通过声明，无真实 GitHub 写入验收声明。

| 门禁 | 结果 / 证据 |
|---|---|
| 全部后端 pytest | `artifacts/p2324-final-green.log`：244 passed、1 skipped |
| P1 离线四组件总验收 | `artifacts/p2324-p1-final.json`：passed，包含关联证据目录 |
| 静态 / 格式 / 锁 | `ruff check src tests scripts`、`ruff format --check src tests scripts`、`uv lock --check` 均通过；91 个 Python 文件符合格式 |
| 旧库副本增量迁移 | `artifacts/p2324-migration.json`：两次初始化后 16 张旧表/40 行不变，10 会话/15 运行可读 |
| 备份 | `artifacts/p2324-backup/`；ZIP 可读、149 项，不含 `.env` |
| 汇总 | `artifacts/p2324-gates.json`，记录证据文件和本批源码 SHA256 |

验收中共享工作区新增了 `/devpilot/me`，首次完整运行加载了接口尚未落地的版本，返回 404；失败日志保留在 `p2324-final-pytest.log`（1 failed、243 passed）。随后接口落地，补齐测试局部 headers 并整理格式；该测试单独 14 项通过，最终全部 244 项通过。前端和该身份接口不是本批 P2.3/P2.4 交付范围，不覆盖其他并行修改，不以最后成功覆盖历史失败。

无提交、推送、真实远端写操作或付费模型调用；没有留下本轮常驻 worker。README、后端运行说明、设计状态、SESSION_HANDOFF 和长期目标第 14 节已追加进度，历史阶段内容保留。
