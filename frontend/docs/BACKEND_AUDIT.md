> 2026-11-05后续核查已推进到P4.1。历史三个GET已交付，71项前端测试及11个隔离后端+BFF浏览器场景通过。当前接口见 [共享契约](../../docs/B2_HISTORY_API_REQUEST.md)，验收见 [P41_EXECUTION](P41_EXECUTION.md)。下文为原P2接口核查快照。

# 前端后端接口核查

更新：2026-11-04，P2 总验收后的进度同步。仅定向检查前端依赖的接口，**不代表通读整个后端**。P2.0–P2.6 当前约定范围已验收；前端仍为开发基线。接口存在、前端接入、浏览器验收通过是三个不同状态。

## P2 最新基线

已读取 [P2 整体验收](../../backend/docs/P2_ACCEPTANCE.md)、[P2.6 记录](../../backend/docs/P26_EXECUTION.md)、最新交接和 `artifacts/p26-gates.json`，并核对最终日志/清单：主环境与独立环境均273 passed、1 skipped、1 warning；双环境各13个故障场景通过；真实 GitHub 治理写入、只读核对和重启防重复验收通过。真实写入源报告为明确标记的治理夹具，不含本次真实模型调用。

本轮只读校验门禁记录中的63个源码 hash和13个证据 hash，全部与当前文件一致；未重跑完整后端测试或再次执行 GitHub 写入。没有变更后端代码、密钥或运行库。

已验收的复用能力包括：不可变动作快照、版本化审批/撤销、自审拒绝、独立 writer MCP、一次性发送许可/操作账本、治理 worker 恢复、取消/期限/撤权、unknown 只读核对、持久 SSE 游标/实时权限检查、统一结果及 actor/attempt 审计。Web 产品查询 API、通用分析恢复及生产 IAM/部署不在该完成声明内。

## 基线

后端位于 backend/，相关入口为 src/devpilot/api.py 和 src/devpilot/governance/api.py，端口 7777。此前核实本地版本为 Agno 3.1.12、FastAPI 0.162.0、Pydantic 2.14.2、MCP SDK 2.3.0，后续以锁文件/实际安装为准。现有存储为 SQLite / LanceDB，不是示意图中的 PostgreSQL。

业务 API 使用 CLI 发放的 Bearer 用户令牌、主体派生身份及项目角色授权。前端省略 user_id，资源权限由后端校验。此前前端基线已最小补充 GET /devpilot/me，返回 user_id 和按项目注册表过滤的授权项目/角色，不含令牌或 credential ID。没有密码注册或外部 IAM 产品端点。

## HTTP 对接表

以下为后端路径，浏览器只访问 Next 同源 BFF。

| 方法 | 路径 | 用途与前端状态 |
| --- | --- | --- |
| GET | `/devpilot/me` | 身份/授权项目，登录与身份查询代码已接入 |
| POST | `/devpilot/tasks` | JSON 创建任务，stream=true 返回 SSE；已有流读取代码 |
| GET | `/devpilot/tasks/{task_id}` | 授权任务/事件/结果；工作台恢复和任务详情已调用 |
| GET | `/devpilot/tasks/{task_id}/events` | 补读/跟随路由；BFF allowlist 与游标转发、工作台手动恢复已接入，端到端网络验收未做 |
| GET | `/devpilot/memories` | 列表；当前前端使用首个授权项目 |
| POST | `/devpilot/memories`、`/devpilot/memories/capture` | 显式记忆捕获；尚无前端表单 |
| PATCH / DELETE | `/devpilot/memories/{memory_id}` | 编辑/删除已有调用，持久化浏览器验收待做 |
| POST / GET | `/devpilot/actions`、`/devpilot/actions/{action_id}` | 动作提案/详情；POST 必须使用 Idempotency-Key；BFF 放行，尚无独立产品操作 |
| GET | `/devpilot/approvals` | 按项目分页；前端仅首个项目第一页 |
| GET | `/devpilot/approvals/{approval_id}` | 详情已有调用 |
| POST | `/devpilot/approvals/{approval_id}/decision` | decision + expected_version；批准/拒绝已有调用 |
| POST | `/devpilot/approvals/{approval_id}/revoke` | 版本化撤销；尚无前端控件 |
| POST | `/devpilot/tasks/{task_id}/resume`、`reconcile`、`cancel` | 治理恢复/核对/取消已验收，前端 UI 未完成；cancel 返回 envelope，reconcile 按身份返回任务或预览 |

任务创建使用 message、授权 project_id、可选 session_id、stream；详情 GET 按 project_id 校验归属。status、outcome、task_completed 含义不同；运行结束不一定业务成功，审批批准也不是外部写入完成证明。以上已有调用均未完成浏览器真实联调。

## SSE 与恢复

- 复用业务 POST SSE。Agno 包有 AG-UI 实现，但当前应用未核实注册 AG-UI，不假设 /agui 可用。
- 流含 id、event、JSON data、X-Task-ID；事件含 event_id、任务标识、timestamp、event_type、stage、status、summary。Unix 秒时间戳需统一转换。
- 已有真实阶段/Agent/工具/上下文事件，未证明模型 token delta 可用；不以定时文字冒充流式生成。
- 流结束后必须 GET 权威任务状态；浏览器断流不代表后端停止。
- 当前 GET events 实现处理 Last-Event-ID、follow 及游标范围。前端支持手动恢复：携带最后事件 ID 补流，按 ID 去重，再 GET 权威任务状态。后端指定 API 回归验证了伪造/跨任务/重复游标拒绝和应用重启后读取；前端单测验证补流服务的游标与去重。浏览器代理真实断线、授权撤销、并发到达和自动恢复仍未验收。
- 历史补读、恢复订阅、进程重启恢复执行、治理恢复分别验收，不能混用结论。

## 治理和资源缺口

P2 writer/worker/恢复及真实 GitHub 治理闭环已验收。UI 仍需处理自审、到期、撤销、重复提交、409、恢复/取消/核对和实际 Issue 结果。必须分别保留 lifecycle/is_terminal、native_status、审批状态、operation_state、late_cancel，不将批准当执行成功，不将 unknown 当作可重新写入。

审批人可见必要动作预览，但不能读申请人的私有任务/事件/上下文。申请人负责 resume/cancel；有权审批人可 reconcile，但返回预览。不能以审批页需要 Trace 为理由放宽隔离。

当前已检查路由未提供前端可直接复用的任务/会话分页列表、聚合统计、MCP Server 管理、知识文档上传/索引管理及 metrics/trace 产品查询。实施前只核查对应 API/测试，优先复用 Agno/AgentOS，通过最小安全业务适配器开放。不可用提示页是过渡状态，不算对应产品模块完成。

## 已验证边界

此前前端开发轮已跑：定向认证14 passed、指定事件测试7 passed，前端typecheck/lint、9个测试及生产构建通过。后端完整273项结果来自P2独立验收，本次未重跑；前端浏览器/模型/GitHub整链 E2E、容器和生产安全尚未验收。

准确字段/请求/返回及拟新增 API 见 [P2 接口契约](API_INTEGRATION.md)，后续顺序见 [P2 后前端实施计划](superpowers/plans/2026-11-04-frontend-p2-integration.md)。
