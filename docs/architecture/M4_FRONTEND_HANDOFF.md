# M4 新架构前端交接与接口契约

2026-11-16。本批后端已部署并通过 [M4 定向验收](execution/M4_ACCEPTANCE.md)。前端由独立对话负责，本批没有修改 `frontend/`；旧 `/devpilot/*` DTO 不能直接套用。所有产品请求经过 Java `/api/v1`，浏览器不得直连 Python 或持有内部服务凭据。

2026-11-17 修复补充：按用户授权，同步调整前端上传上限/禁用提示与 BFF、Java、Python 知识链路；下述上传容量及证据片段规则已更新。M4 初版的阶段记录保留。

## 身份、项目与能力

- 支持本地 Bearer 认证，以及 M2 已实现的 Redis 会话。`POST /auth/session` 使用 Bearer 交换会话；`GET /auth/csrf` 返回 `token/header_name`，Cookie 会话的变更请求携带该 CSRF 头，`DELETE /auth/session` 退出。BFF 必须转发 Cookie/Set-Cookie；不得继续维护独立 SQLite 权限事实。当前虚拟机 HTTP 只绑定 loopback，接入方式见 [运行说明](../../deploy/m4/README.md)。
- `GET /me` 返回 `{tenant_id,user_id,projects:[{project_id,role}],capabilities}`。capabilities 当前 analysis/knowledge/memory/mcp_readonly=true，governance/github_writer=false；这些是部署能力，按钮权限还须结合项目角色。READER 可读，不能提交资源变更或主动检查 MCP。
- 列表/搜索等请求显式携带 `project_id`；tenant/user/credential/config_version 由服务端推导。未知字段拒绝，不能提交模型密钥、文件路径或 MCP 地址。项目不可见通常返回 404；无权限动作返回 403。退出/切换项目应清理缓存、轮询和 SSE。
- 分页统一 `limit=1..100`（默认20）、`offset>=0`。时间：SQL 查询时间由 Spring 序列化，记忆/MCP `checked_at/timestamp` 是 Unix 秒；不要套用旧 UI 的毫秒假设。

## 任务、会话与基础观测

| 接口 | 输入与返回 |
|---|---|
| `POST /tasks` | JSON `{project_id,message,session_id?}`；`Idempotency-Key`；202，沿用 M2 任务 DTO |
| `GET /tasks/{taskId}` | 当前任务状态，包含 lifecycle/outcome/task_completed/report_ref |
| `GET /tasks/{taskId}/report` | 已发布 JSON 报告；继续展示来源及上下文信息 |
| `POST /tasks/{taskId}/cancel` | 分析任务取消；不等于治理动作取消 |
| `GET /tasks` | project_id，分页，可选 lifecycle/session_id；`{items,total,limit,offset}`，仅本人任务 |
| `GET /conversations` | project_id，分页；items 含 session_id/created_at/task_count/last_task_at，仅本人会话 |
| `DELETE /conversations/{sessionId}` | project_id；仅本人，200 `{deleted:true,session_id,project_id}`，重复删除返回相同结果 |
| `GET /tasks/{taskId}/stream` | 持久 SSE，事件名 `task.event`，id 为服务端 event_id；重连携带 `Last-Event-ID`，错误/退出/撤权后停止连接 |
| `GET /insights` | project_id；totals、duration、usage 和 duration_basis |

`lifecycle` 为 QUEUED/DISPATCHED/RUNNING/SUCCEEDED/FAILED/CANCEL_REQUESTED/CANCELLED。执行成功不等于业务完成，仍以 `outcome/task_completed` 判断。SSE 每次约25秒后正常结束，客户端重连补读并按 id 去重；不能将短连接结束判成任务失败。续聊使用服务端返回的 session_id，任务历史从 `/tasks?session_id=...` 读取，不开放原生 Agno 管理端点。

2026-11-17 新增会话删除，Java V11迁移为`analysis_session`增加`deleted_at`。删除采用软删除，会话列表和总数过滤已删除项；按`session_id`读取轮次及使用新幂等键续聊返回404。任务中心继续提供关联任务/报告，进行中的任务继续执行。本人可读项目的角色均可删除自己的会话，ADMIN删除其他用户会话返回404。删除事务与任务提交按credential→project→session顺序加锁。Cookie请求携带CSRF。前端会话行提供删除按钮及确认框，删除当前会话后清理其缓存、事件连接、待确认续聊请求和URL，转入新会话。

`insights.totals` 含 tasks/completed/failed，completed 指 `task_completed=true`；duration 含 measured_tasks/average_task_wall_ms，口径为创建至终态（含队列），不能当作模型耗时。usage 含 reported_requests/missing_requests/input_tokens/output_tokens/status；没有可用请求用量时 totals 为 null、status=unavailable，显示“未采集”，不能显示0或推算账单。本批仅基础聚合，旧时间趋势、角色面板和治理统计没有同等新接口。

## Knowledge：作业提交、轮询、发布

| 接口 | 输入与返回 |
|---|---|
| `GET /knowledge/documents` | project_id，分页；`{documents:[{filename,content_hash,size_bytes}],total,limit,offset}` |
| `GET /knowledge/documents/{filename}` | project_id；`{filename,content,content_hash}`，路径段需编码 |
| `POST /knowledge/documents` | `{project_id,filename,content}`，必须 `Idempotency-Key`；202 作业 |
| `DELETE /knowledge/documents/{filename}` | project_id，必须 `Idempotency-Key`；202 作业 |
| `POST /knowledge/reindex` | `{project_id}`，必须 `Idempotency-Key`；202 作业 |
| `GET /knowledge/jobs/{job_id}` | 仅本人作业，返回见下方 |
| `GET /knowledge/index` | project_id；`{config_version,knowledge_version,blocked,jobs:[最近10项]}` |
| `POST /knowledge/search` | `{project_id,query,limit?}`；query最长500，limit1..5；`{items:[...]}` |

作业 DTO：`{job_id,project_id,action,status,base_version,target_version,error_code}`。action=UPLOAD/DELETE/REINDEX，status=PENDING/RUNNING/SUCCEEDED/FAILED。每2秒轮询至终态即可；202不代表已经可检索。每项目只允许一个活动作业，409 RESOURCE_JOB_ACTIVE。相同 key/正文重试返回原作业，改变正文返回409 IDEMPOTENCY_CONFLICT；新用户操作生成新 key。

上传仅 UTF-8 文本 `.md/.txt`。2026-11-17 单文档上限扩为 **3MiB（3,145,728 UTF-8字节）**，每项目最多200篇，不接收 multipart/任意宿主路径。文件名最多128字符且UTF-8最多240字节，拒绝目录分隔符、隐藏名和系统保留名。已存在文件返回409 DOCUMENT_EXISTS；本批没有覆盖编辑接口。上传端点的JSON传输上限为 `6 × 3MiB + 128KiB`（19,005,440字节），涵盖JSON转义与元数据，不能将此传输余量当成文档容量；其余公共资源请求仍最多256KiB。空白内容拒绝，超出文档上限返回413。

成功构建并校验后才发布新版本；上传/重建失败保留旧索引。删除提交立即隐藏文档、撤销旧执行授权并使项目 blocked；此时搜索和新任务返回409 RESOURCE_CHANGE_PENDING，直至发布成功。删除失败仍保持blocked，操作员修复后提交 REINDEX 恢复，不能把失败显示成已恢复可用。

检索项沿用实际引擎字段 source/content/score/content_hash/evidence_id/project_id/lexical_score/retrieval_method。其中 project_id 是检索内部作用域散列，不是前端选中的项目 ID；不能反向当作请求 project_id。

2026-11-17 起，检索 `content` 最多4000字符，为完整原文中的连续片段（优先包含查询词）；`content_hash` 仍绑定完整原文UTF-8字节，证据校验继续核对原文件。文档详情接口仍返回完整原文。工作区MCP `read_project_file` 的64KiB上限保留，与知识文档容量分开。上传不可操作时，前端应显示索引读取失败、未发布变更、活动作业或未确认提交等具体原因。

## Memory：版本与显式事实

- `GET /memory?project_id=...&limit=20&offset=0` → `{items,total,limit,offset}`。包含同 tenant/user 的全局偏好及当前项目记忆，不表示其他项目的项目事实可见。
- `POST /memory`：`{project_id,request_id,kind,key,value,scope,source_quote?}`。kind=user_preference 对应 scope=user，kind=project_fact 对应 scope=project。value 最多6000字符，key最长128，source_quote最长2000。禁止创建 task_episode；列表可能包含只读的任务情景。
- `PUT /memory/{id}`：同创建字段，加 `expected_version`，保持原kind/key/scope身份；更改value。`DELETE /memory/{id}`：JSON `{project_id,request_id,expected_version}`。
- create/update 返回原生 MemoryRecord：id/version/kind/key/value/scope/source_type/source_ref/source_quote/created_at/updated_at/expires_at；delete 返回 `{deleted:true,memory_id,version}`。版本冲突409，重新读取后由用户决定；不自动覆盖。任务情景不开放手工修改删除。
- request_id 格式 `[A-Za-z0-9][A-Za-z0-9._:-]{0,127}`。同请求重放原结果，内容不同409。删除保留不可见 tombstone 及递增版本，防止旧运行提交覆盖本次删除；无需前端提交内部指纹。

## MCP：固定只读配置

| 接口 | 返回/行为 |
|---|---|
| `GET /mcp/servers?project_id=...` | `{project_id,servers}`；固定 project-readonly，read_only=true，含当前用户 last_check |
| `GET /mcp/servers/project-readonly/tools?project_id=...` | 实际 stdio 发现，同下检查结果并保存，不是静态工具表 |
| `POST /mcp/servers/project-readonly/check` | `{project_id}`；主动检查要求非 READER |
| `GET /mcp/calls?project_id=...&task_id=...` | task_id可选，分页；`{items,total,limit,offset,coverage:"m4_terminal_events"}` |

发现返回 server_id/status/tools/tool_count/checked_at/duration_ms/error_code，status=ok/timeout/unavailable；HTTP200也要检查status。tools 含 name/description/input_schema/read_only/configured_available。只有既有六个受信任只读工具；GitHub工具是否配置可用由 configured_available 判定，发现成功不表示已实际访问远程仓库。并发检查最多2个，超时10秒，忙返回409。

历史只记录 M4 起实际执行的终态元数据：event_id/execution_id/task_id/stage/tool/status/duration_ms/timestamp/server_id/attribution；没有参数、原始输出或密钥。列表仅本人作用域，不回填旧任务，空列表不能解释成历史从未调用。

## 独立前端验收门禁

在新上游实际完成会话登录/退出重放、项目切换清理、SSE重连补读及跨实例、任务/报告/续聊、知识上传→发布→检索→删除、记忆版本冲突与MCP检查；READER/跨项目拒绝要在浏览器观察。保留真实API证据，不用静态数据替代。当前后端六组门禁不构成这些浏览器验收通过；前端记录补齐后才能关闭 M4 整体产品门禁。治理入口按能力不可用展示，M5独立实现。
