# P2.5：API、SSE 与审计整合

2026-11-04，当前约定范围已完成。范围为 P2 Task 9；延续现有 Agno/AgentOS、SQLite 与本地访问令牌/项目角色。P2.6 的真实仓库写入和完整故障矩阵不在本批执行。

## 实施清单

- [x] 核对 P2.3/P2.4 代码与执行记录，备份源码和数据库；不改 `.env`。
- [x] 统一治理任务 JSON、GET、操作返回和审批预览的结果契约，区分原生状态、业务生命周期和完成判定。
- [x] GET 持久事件流；以服务端已存在且属于当前任务的 event_id 验证 Last-Event-ID，拒绝伪造/跨任务/重复游标。
- [x] 共用 POST/GET SSE 实现；重连按持久序号去重，历史 pause 不截断后续事件，暂停和待核对不报完成，断连不取消后台任务。
- [x] 流式读取持续重新授权，审批人只能看必要预览，不能读取他人的任务/事件/私有上下文。
- [x] 补齐审批、授权、claim、恢复、取消、核对/结果审计，记录用户与服务身份并避免凭据和原始上下文泄露。
- [x] 定向失败用例、完整后端回归、P1 离线、迁移副本和静态/格式/锁检查。
- [x] 追加 README、交接和长期基准；明确下一阶段与证据边界。

备份：`artifacts/p25-backup/source-before-p25.zip`（114 项、不含 `.env`）、`state-before-p25.db`。只在临时库和 localhost 夹具上验证，不执行真实 GitHub 写入。

## 已完成实现

- `observability.py` 以单个 SQLite 读取快照读取任务、操作账本、事件和游标；增加 `lifecycle/is_terminal/reason_code/native_status`，发布结果只从核验后的 operation ledger 生成，并要求 operation succeeded 才声明业务完成。核对成功会清除历史 `remote_result_unknown` 原因。审批预览复用同一派生结果字段，同时剔除事件流及源运行 ID。
- `GET /devpilot/tasks/{task_id}/events` 验证 Last-Event-ID 是当前任务持久事件的 ID，支持历史重放及后续轮询；无 ID 从头读取。未知/审批暂停是非终态，流在可恢复点交付后断开，重连读取后续新事件。活动流轮询和发送每个事件前均重验本地令牌、账号状态、项目角色和任务所有权。POST `/devpilot/tasks` 不接受 Last-Event-ID 来误启动新任务；跨任务和伪造游标在发送 SSE header 前返回 400。
- 治理任务与既有分析共用持久事件流格式和服务代码。审批、授权拒绝、claim、resume/recovery、一次性消费、发送结果、取消和核对事件关联 action/approval/operation/hash、原生 run/session/attempt 与 actor 类型/id。发送授权审计和 dispatching 转换在同一个 SQLite 事务中提交；审计失败会阻止发送许可消费。日志、事件和返回数据不包含 bearer 凭据或原始上下文。
- 治理提案仍返回 202，附 `Location` 与 `X-Task-ID`；其中 Location 指向受保护任务查询并保留项目作用域。

## 测试覆盖

新增 `tests/test_governance_events.py` 覆盖 JSON/GET/SSE/审批预览字段一致、waiting/reconciliation/failed/cancelled/completed 生命周期、暂停事件重放、可信游标与跨任务拒绝、另一进程写入后续事件、真实 localhost HTTP 断开/重连、令牌中途撤销停止输出、账号停用/角色撤权、审批人数据隔离、actor 审计和审计原子性。

HTTP/SSE 轮询部署在单一应用进程时使用与 POST 相同的 SQLite 文件，因此可跨应用实例读取已提交事件；活跃 stream 在权限失效后停止继续输出，HTTP stream 建立后无法把已发出的响应改成新的 401，客户端可在重连时收到正常认证状态码。通用多主机部署、SSE 代理配置和真实浏览器 UX 仍需部署阶段验证。

## 最终结论与验收（2026-11-04）

**P2.5 / Task 9 当前约定范围完成；P2 整体未完成，下一批 P2.6 / Task 10–11。** 最终完整后端回归 **264 passed、1 skipped、1 warning（233.99 秒）**。跳过为既有 Windows symlink 用例，warning 为 Agno 上游重复 OpenAPI operation ID。P1 总场景仍为 Mock 离线验收，不将它表述为真实模型或远端写入证据。

| 门禁 | 结果 / 证据 |
|---|---|
| 全量后端测试 | `artifacts/p25-final-pytest.log`：264 passed、1 skipped、1 warning |
| P2.5 事件/API 定向 | `artifacts/p25-final-targeted.log`：28 passed；新增治理事件矩阵独立运行 `artifacts/p25-events-green.log`：20 passed |
| P1 四组件离线场景 | `artifacts/p25-p1-final.json`：passed |
| 静态、格式、锁 | `ruff check src tests scripts`、`ruff format --check src tests scripts`、`uv lock --check` 通过；93 个 Python 文件格式通过 |
| 旧库副本 | `artifacts/p25-migration-final.json`：两次迁移；16 张表、40 行不变；10 会话、15 运行可读；原备份不变 |
| 汇总及源码哈希 | `artifacts/p25-gates.json` |

验收全程使用临时 SQLite、localhost HTTP 和合成账号/令牌；无真实 GitHub Issue 写入、无付费模型调用、无 `.env` 内容进入源码备份；没有留下服务或 worker。未创建提交或推送。P2.6 仍需用户指定可写测试仓库及最小权限写令牌，完成故障矩阵与真实场景 C；多主机部署、反向代理和浏览器实际重连归 P4/部署验收。

本结论覆盖本文件开头的实施中状态。`LONG_TERM_GOALS_AND_ACCEPTANCE.md` 第 12–14 节及 `SESSION_HANDOFF.md` 下方的 P2.3/P2.4 内容保留各自阶段的历史快照；其“下一批 P2.5”“SSE 待后续”描述由本节和本批当前进度追加覆盖。当前下一阶段是 P2.6。
