> 2026-11-06第二批更新。工作台提案入口、同键恢复和固定快照已接真实POST actions及授权GET。查找既有源提案复用审批分页，跨页变动时阻断并重新核对。具体范围见 [第二批记录](P42_BATCH2_EXECUTION.md)，可选源任务过滤建议见 [共享同步](../../docs/P42_FRONTEND_BATCH2_SYNC.md)。

> 2026-11-06 MCP更新。四个管理接口已接BFF、service/schema和产品页面，真实stdio及工作流调用历史已有隔离浏览器证据。正式字段、权限和历史口径见 [MCP契约](../../docs/P43_MCP_API_CONTRACT.md)，当次门禁见 [MCP前端记录](P43_MCP_EXECUTION.md)。

> 2026-11-06 P4.2第一批更新。前端统一服务已覆盖任务筛选分页、审批分页和提案/决定/撤销/恢复/取消/核对。详情及治理响应校验项目和对象，未知状态保留原值。参数与返回依据 [P4.2后端契约](../../docs/P42_BACKEND_FRONTEND_CONTRACT.md)，实现和消费层验证见 [P42_EXECUTION](P42_EXECUTION.md)。完整治理浏览器流程按后续批次验收。

> 2026-11-05 P4.1更新。三个历史GET已实现，会话列表/详情已通过真实后端+BFF浏览器联调，任务列表GET已验证BFF查询。当前契约见 [B2_HISTORY_API_REQUEST](../../docs/B2_HISTORY_API_REQUEST.md)，验收见 [P41_EXECUTION](P41_EXECUTION.md)。

> 2026-11-06第三批更新。审批状态筛选/分页、当前版本决定/撤销与治理resume/cancel/reconcile已接入产品页面。活动详情5秒GET，审批人使用安全预览。BFF按实际读取长度兼容bodyless resume，具体口径和证据见 [第三批记录](P42_BATCH3_EXECUTION.md)。

# P2 完成后的前端接口契约

2026-11-06总览观测更新。Dashboard复用GET tasks的total/最近记录、lifecycle与时间筛选，以及GET approvals的pending total。Observability复用GET tasks/task和既有事件适配。当前未开放新的聚合路由，完整快照与趋势按 [后端适配请求](../../docs/INSIGHTS_FRONTEND_BACKEND_SYNC.md) 待交付。实现和验证见 [第五项记录](INSIGHTS_EXECUTION.md)。

2026-11-06资源更新。Memory页面消费P4.3列表筛选分页和既有捕获/编辑/删除，Knowledge七条已交付接口加入精确BFF白名单及运行时schema，页面使用项目整体重建。索引超时先GET持久状态，权限重查成功后恢复显示。正式字段依据 [Memory契约](../../docs/P43_MEMORY_API_CONTRACT.md) 与 [Knowledge契约](../../docs/P43_KNOWLEDGE_API_CONTRACT.md)，实际门禁见 [资源执行记录](P43_RESOURCES_EXECUTION.md)。

2026-11-06第四批更新。任务中心页面已消费 GET tasks 的 q/lifecycle/workflow_id/started_from/started_before/limit/offset，创建时间按本地输入转Unix秒，URL保留当前条件。GET task 详情按权威 session_id 跳转工作台。列表409最多补读一次，持续冲突提供手动刷新，422保留输入。接口继续复用 [P4.2契约](../../docs/P42_BACKEND_FRONTEND_CONTRACT.md)，当次证据见 [第四批记录](P42_BATCH4_EXECUTION.md)。

更新：2026-11-04。基线为 [P2 整体验收](../../backend/docs/P2_ACCEPTANCE.md)、[P2.5 契约说明](../../backend/docs/P25_EXECUTION.md) 和当前定向检查的业务/治理路由。本文中“现有”表示源码已实现；“拟新增”表示前端产品化所需的最小业务适配器，尚不可调用。

## 2026-11-07 聚合接入

GET `/devpilot/dashboard` 与 `/devpilot/observability/summary` 已加入精确BFF白名单、运行时schema及统一service。必填project_id；可选started_from/started_before采用任务创建时间半开区间，观测另支持精确workflow_id。单快照权限null、服务端生成时间、UTC桶边界、采样和时长口径见 [正式契约](../../docs/INSIGHTS_API_CONTRACT.md)。当前页面已消费两接口，不再以多个TaskPage请求合成Dashboard。409最多只读重取一次，作用域不符拒绝，授权失败清理。实现与验证见 [补全记录](INSIGHTS_COMPLETION_EXECUTION.md)。

## 认证和代理

浏览器 → Next.js 同源 `/api/*` → 内网 DevPilot `/devpilot/*`。业务 Bearer 仅由 BFF 携带；模型、AgentOS 管理和 MCP 凭据不得进入浏览器。后端身份来自认证主体，前端不发送自行指定的 user_id。

现有 `POST /api/session` 校验业务令牌及 `/devpilot/me`，创建固定8小时的服务端Web session；`GET /api/session/me` 返回安全身份；`DELETE /api/session` 撤销服务端记录并清除Cookie。浏览器仅持随机ID，SQLite只保存ID hash与AES-GCM加密Bearer；轮换/退出/上游401使旧ID失效。退出不撤销独立后端令牌。生产限流与HTTPS部署见 [部署教程](../../deploy/README.md)，当前验证边界见 [执行记录](DEPLOYMENT_EXECUTION.md)。

## 已有业务 API

| 方法 / 后端路径 | 请求契约 | 返回及前端用途 |
| --- | --- | --- |
| GET `/devpilot/me` | Bearer | `user_id`、`projects[{project_id,roles}]`；统一身份/项目选择 |
| POST `/devpilot/tasks` | `{message,project_id,session_id?,stream}`；message 1–8000 字符 | 非流式任务视图；流式 SSE + `X-Task-ID`。不接受 Last-Event-ID，避免重连变成新任务 |
| GET `/devpilot/tasks/{task_id}` | `project_id` | 授权任务视图；流结束/刷新后的权威状态 |
| GET `/devpilot/tasks/{task_id}/events` | `project_id`、`follow=true/false`；可选 `Last-Event-ID` | 只接受当前任务已持久化事件 ID；无游标从头补读；错误游标 400 |
| GET `/devpilot/memories` | project_id、可选scope/kind/q，分页limit/offset | `{memories,total,limit,offset}`；排除task_episode和过期记录；前端显式limit=20 |
| POST `/devpilot/memories` 或 `/capture` | `{project_id,message}` | 捕获显式记忆；校验/过滤由后端决定 |
| PATCH `/devpilot/memories/{id}` | `{project_id,value}`；value 1–2000 字符 | 更新后的记录，不是前端当前 textarea 的 6000 字符限制 |
| DELETE `/devpilot/memories/{id}` | `project_id` | `{deleted:true}`；确认后刷新验证 |
| POST `/devpilot/actions` | `{source_task_id}` + 必填 `Idempotency-Key`（1–256 字符） | 202，不可变动作预览，`Location`、`X-Task-ID`。源任务由服务端绑定，不允许客户端改写仓库/正文/hash |
| GET `/devpilot/actions/{id}` | Bearer | 动作与治理结果；他人的审批预览剔除源任务/源 run 标识 |
| GET `/devpilot/approvals` | 必填 project_id；limit 1–100，offset≥0；可选 execution_state | `{approvals,total,limit,offset}`，后端按授权和 guard 状态筛选；前端第三批接入状态与分页 |
| GET `/devpilot/approvals/{id}` | Bearer | 同一动作预览；审批人不因此拥有私有任务/事件读取权 |
| POST `/devpilot/approvals/{id}/decision` | `{decision:"approve"/"reject",expected_version:整数≥1}` | 更新预览；后端拒绝自审、到期及版本冲突 |
| POST `/devpilot/approvals/{id}/revoke` | `{expected_version:整数≥1}` | 更新预览；只允许后端许可的 pending/ready 撤销 |
| POST `/devpilot/tasks/{id}/resume` | 无业务 body；治理任务、申请人角色/归属校验 | 当前治理任务视图；可能推进真实副作用，禁止自动重试写请求 |
| POST `/devpilot/tasks/{id}/cancel` | 无业务 body；治理任务、申请人校验 | **`{cancel_result,task}`**，不能按 TaskResult 直接解析 |
| POST `/devpilot/tasks/{id}/reconcile` | `{issue_number?:整数≥1}` | 申请人返回任务视图；另一审批人返回必要动作预览。只读核对外部结果，不重发 Issue POST |

GET task / event 保持用户私有。developer 可管理自己的治理任务；approver 可看项目必要预览、决定/撤销/核对，但不能读取申请人的完整 task/session/trace。viewer 可读自己的任务/记忆，不因此拥有运行或审批权限。UI 根据角色和归属提供入口，服务端仍是唯一授权边界。

## 任务与操作状态

任务适配层至少保留：`task_id`、`run_id`、`session_id`、`workflow_id`、`attempt_no`、`project_id`、`status`、`native_status`、`lifecycle`、`is_terminal`、`outcome`、`task_completed`、`reason_code`、`cursor`、`last_sequence`、`content`、`events`。治理任务另有 `kind`、`action_id`、`approval_id`、`operation_id`、`operation_state`、`issue_number`、`issue_url`、`late_cancel`。

`workflow_id=devpilot-publish-issue` 标识当前治理发布工作流；普通分析为 `devpilot-analysis`。不得仅因存在 cancel/resume 路由而向普通分析开放这些命令。

| 生命周期 / 情况 | UI 含义 | 可执行动作原则 |
| --- | --- | --- |
| running / recovering / pending | 运行/恢复/等待推进，按返回状态展示 | 订阅/查询；治理申请人可按权限请求恢复 |
| waiting_approval / paused | 等待审批/暂停，非终态 | 申请人查看状态；审批人在必要预览中决定 |
| cancel_requested | 正在取消，结果尚未确定 | 继续查询；不立刻显示“已取消” |
| reconciliation_required | 外部结果待核对，非失败或成功断言 | 手动只读核对，不自动重提动作或重新 POST |
| cancelled | 服务端确认取消终态 | 显示取消结果；若有外部结果仍要展示 |
| completed | 执行结束 | 业务成功还需 task_completed/outcome；发布结果以成功 operation 账本为准 |
| failed | 失败终态 | 展示安全 reason_code；不给治理副作用提供“重新提交”快捷重试 |
| 未知新值 | 无法识别的服务端状态 | 保留文字与安全刷新入口，禁用不可推断的写操作 |

操作 `prepared → dispatching → succeeded/unknown/...` 与审批 `pending/ready/...` 是不同维度。`unknown` 或 `dispatching` 不允许盲重发；`cancel_result=action_in_flight` 表示请求可能已发出，`late_cancel=true` 可能与真实成功并存。原生 PAUSED 可能与业务已核对成功并存，不能只按 native_status 给成功/失败标签。

## SSE

原始事件包含 event_id、sequence、task/run/session/workflow/attempt、Unix 秒 timestamp、event_type、stage、status、duration_ms、usage、estimated_tokens、source_refs 和 summary。摘要可含 actor_type/actor_id 及动作关联 ID。适配器应保留必要字段和安全 `result`，不把它们丢弃后再用 UI 猜测状态。

- 按 event_id 去重，按 sequence 展示。GET 返回的事件也经过同一日期/类型适配。
- 单个快照最后一条事件可以携带当前 result；重放到历史 pause 不应使客户端提前终止。
- follow=true 在 waiting_approval、paused、reconciliation_required 等可恢复点主动结束；这是正常协议行为。EOF 后 GET 当前结果，不应无限快速重连。
- 运行时网络错误可用指数退避（1、2、4、8、16 秒，最多 5 次，含抖动）GET 重连；暂停点等待明确恢复/审批后的刷新，或低频安全 GET 状态查询。用户主动断开不自动连接。
- 401/403/404 停止读取并清理相关缓存；400 游标错误提示重新读取，不能 POST 新任务；429 遵守 Retry-After，5xx 达上限保留手动恢复入口。
- 服务端已持续重验权限。流建立后撤权只能关闭流，前端必须再查询/重连以确定权限；不能将 EOF 当作成功。
- 当前没有已验收的模型 token delta 或 AG-UI endpoint。只渲染真实阶段与结果，不模拟 token。

## B1 前端适配实现

前端现已通过 Zod `TaskViewSchema`、`CancelResponseSchema`、`ActionPreviewSchema` 和身份 schema 校验网络边界，同时保留 schema 未知字段以兼容后端扩展。取消响应按 `{cancel_result,task}` 解析；核对结果先检查完整任务视图字段，再分为申请人 TaskView 或审批人 ActionPreview，审批人分支不补查对方 task/events。

`getTaskPresentation` 以业务账本字段为准：等待审批、暂停、恢复中、取消请求、核对中、未知生命周期均不标记成功；`native_status=PAUSED` 不覆盖已完成账本，`late_cancel` 与成功结果并列显示。SSE/GET 事件都使用同一映射器，Unix 秒转换为 ISO 时间并保留序号、attempt、usage、source_refs、actor、result。

BFF 对写请求强制同源 Origin（生产需配置 `APP_ORIGIN`），请求体上限 1 MiB 并校验 JSON；会话表单上限 4 KiB。代理只开放审核过的路径/方法，常规请求 20 秒、SSE 请求 180 秒超时；上游非成功正文不透传，401 清 Cookie，Location 仅转换同源路径，Retry-After/X-Task-ID/X-Accel-Buffering 与 Last-Event-ID 按协议转发。写请求不自动重试。

## 历史查询与后续资源契约

2026-11-05，任务/会话三个历史GET已实现，会话UI及三个GET的BFF查询已完成P4.1工程联调。字段、排序与权限以 [正式契约](../../docs/B2_HISTORY_API_REQUEST.md) 为准，下表其他资源查询按后续批次推进。

下表为早期规划快照。任务/会话和MCP当前已交付，Memory与Knowledge已有独立后端契约。接入时以共享docs中的当前正式契约为准，Dashboard和聚合观测继续按后续阶段推进。

| 产品 API 规划快照 | 范围和数据来源 |
| --- | --- |
| GET `/devpilot/tasks` | 当前用户/授权项目的分页历史，过滤状态/时间/关键字；绑定表、原生运行结果和统一 result 派生状态 |
| GET `/devpilot/sessions` | 当前用户/项目分析会话摘要，分页；只从已授权任务绑定聚合，不开放无绑定旧会话 |
| GET `/devpilot/sessions/{id}` | 同 scope 的已绑定 runs、经脱敏/白名单序列化的对话与结果；不能把原生 session 全量 dump 给浏览器 |
| GET `/devpilot/dashboard` | 任务总数/状态、本人或授权预览的审批数量、近期任务；指标时间范围与覆盖率明确 |
| GET `/devpilot/mcp/servers`、`/{id}/tools` | 受信任注册配置与后端 MCP 只读发现；不返回 stdio 命令参数/环境凭据或接受任意服务器地址 |
| POST `/devpilot/mcp/servers/{id}/check` | 受信任服务器 ID、服务端超时/授权；只读检查，不运行模型或任意工具 |
| GET `/devpilot/mcp/calls` | 从授权事件读取工具调用历史；不泄露他人任务内容 |
| GET/POST `/devpilot/knowledge/documents` | 项目受控文档目录的清单/上传；初期沿用后端已支持 Markdown/TXT、单文件≤64 KiB，不声称 PDF 可用 |
| DELETE `/devpilot/knowledge/documents/{id}`；POST `/{id}/reindex` | 元数据/索引状态可持久查询，沿用真实索引器；执行与查询互斥或使用可靠索引作业，不在浏览器模拟 |
| POST `/devpilot/knowledge/search` | 项目授权检索测试，返回实际片段/分数/来源；同名文件按项目隔离 |
| GET `/devpilot/observability/metrics`、`/traces`、`/traces/{task_id}` | 当前用户/项目有权访问的安全聚合/trace，不给 approver 角色扩大私有 task 权限 |

任务/会话分页统一返回 `{items,total,limit,offset}`，limit默认20、最大100。任务按started_at DESC/task_id DESC，会话按updated_at DESC/session_id DESC，详情轮次按started_at ASC/task_id ASC。当前服务器历史、搜索分页与续聊已验收，具体语义见共享正式契约。

模型指标以角色 Agent 调用为口径（包含工具耗时），不是供应商 HTTP 次数；并行耗时不相加当总耗时。usage 缺失用 null/未采集和覆盖率，不填 0；不在缺少定价/模型账单时计算费用。后续资源契约须在对应任务开始时定向核查真实服务签名并固化 OpenAPI 测试。
