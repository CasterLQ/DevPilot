# M4 前后端同步项

更新于 2026-11-17，配合前端第四批及真实修复。

## 2026-11-17 会话标题前端适配，模型归纳待后端

用户希望会话名称根据第一条用户消息归纳，接近 Codex 的自动命名体验。前端已优先读取会话列表中的可选 `title`，其次读取可选 `first_message`。当前已部署的列表接口只有会话 ID、时间和任务数，因此前端通过现有 `GET /api/v1/tasks?project_id=...&session_id=...&limit=1&offset=task_count-1` 读取最早一轮的真实 `goal`，清理开头礼貌用语、选取首句并限制为 24 个字符，作为过渡短标题。历史会话刷新后也可显示，续聊继续使用第一轮消息。读取保持当前身份和项目边界，后端权限错误沿用现有历史访问错误提示。

当前实现属于首句提炼，模型语义归纳尚待后端提供。请后端在 `GET /api/v1/conversations` 的每项增加可空 `title`，建议以第一条用户消息生成简短主题并持久化，语言跟随用户，后续轮次保持标题稳定。建议异步生成，生成期间或失败时可空并允许重试，标题生成失败应允许原任务继续。生成应复用后端模型配置、身份隔离和配额规则。历史会话需支持补齐标题。可同时返回 `first_message` 作为过渡回退，减少前端逐会话读取任务的请求。前端已经兼容这些可选字段，后端补齐后会优先展示真实归纳标题。当前页面每次读取 8 条会话，旧接口通常额外读取每条会话最早一轮 1 次，任务数变化时会校正分页偏移。

前端定向测试覆盖服务端标题优先、真实首条消息回退、短标题截断及现有分页删除交互。模型生成与持久化仍待后端实现和联调。

## 2026-11-17 会话删除已部署

新增`DELETE /api/v1/conversations/{sessionId}?project_id=...`，200返回`deleted=true/session_id/project_id`。本人所有可读项目角色可删除自己的会话，重复请求幂等；跨用户/项目/租户404。服务端`deleted_at`保存删除状态，列表和总数过滤，轮次读取及新续聊404。任务、报告和治理记录保留在任务中心，后台任务继续执行。前端增加确认弹窗、错误重试、当前会话缓存/URL/流与待确认续聊清理，删除分页末项后回到前页。VM独立合成SQL会话经真实BFF的6组验收通过，模型调用0。复现脚本为`tests/acceptance/conversation_delete.py`，运行前需将VM回环33000转发至本机localhost:3000。

## 2026-11-17：知识上传与搜索修复已部署

用户授权后，前后端容量统一为3MiB，新增上传禁用原因；Python共享模型并限制推理并发，保留engine 1.5GiB限制并增加退出恢复策略。3MiB实测同时发现并修复资源worker排序大JSON引发MySQL 1038的问题。

统一VM全部Python镜像后，真实Next BFF→Java→资源worker→发布→全文读取→6次连续/4路并发尾部检索通过，engine峰值1018.39MiB且无OOM，临时文档已删除/测试项目停用。详见 [修复及验收](execution/KNOWLEDGE_UPLOAD_REPAIR_20261117.md)。本次不是新增浏览器文件选择验收，M5样本和READER浏览器项仍按原交接。

前端后续已补原生浏览器文件选择验收，拒绝3MiB+1字节，并完成96KiB文档上传、发布、全文hash、尾部检索和删除发布。另修复UTF-8 BOM字节保留及发送期间的提示优先级，20项定向测试与typecheck/lint/build通过，过程追加在同一专项说明。知识上传与稳定检索协作项已关闭。

## 2026-11-17：原知识搜索引擎 OOM 故障记录（已修复）

下列内容保留故障发生时的观察与当时请求，处理结果以上方新验收为准。

- 环境：VM `192.168.88.128`，Compose `devpilot-m1-20261116`；本机 Next BFF 通过 SSH 连接 Java 38080。
- 测试项目 `m4-45bd008b96`，operator/ADMIN。浏览器上传临时 UTF-8 文档后，UPLOAD 作业 SUCCEEDED、config_version 3→4、knowledge_version 已更新；读取该文档返回 200 且内容包含唯一词 `frontend-fix-cobalt-20261117`。
- 普通检索返回 2 个既有来源，未命中新文档；唯一词搜索 `POST /api/v1/knowledge/search` 真实返回 503、code=ENGINE_UNAVAILABLE，随后文档内容读取也返回 503。不能将该次新文档检索判为通过。
- 已确认容器 `devpilot-m1-20261116-agent-engine-1` 退出 137、State.OOMKilled=true、restart_policy=no。控制面仍健康。仅恢复退出的 engine 容器，未改资源限制/模型/权限/数据库；恢复后既有文档内容读取重新返回 200。
- 请求后端复现发布后搜索并检查模型/索引加载时的内存峰值、进程资源配置和恢复行为，给出不会 OOM 的新文档检索闭环证据。前端保留真实 503，不伪造空结果或自动重提写操作。
- 本轮临时文档已删除，DELETE 作业 `resource-a4238a5d-6017-480e-8249-626932bd0752` SUCCEEDED、blocked=false；临时项目事实也已清理。复现可用相同唯一词的新 UTF-8 小文档，不能删除既有文档。详细证据见 [前端执行记录](../../frontend/docs/M4_M5_M6_FIX_EXECUTION_20261117.md)。

## 2026-11-17：M5 多身份样本待交付

当前 VM 治理账本为空，governance_backend=true、governance=false、github_writer=false。前端保留这些能力门控；新建/审批不会因账本可读而自动开放。本批已修复 Java 来源识别、入口连线、权限拒绝清理及操作取消，并完成组件级回归。

若要关闭真实浏览器 M5 状态转换门禁，需要后端在隔离验收环境提供合格源报告/治理动作样本及申请人、独立审批人、READER 的业务令牌引用，并明确该环境允许的能力；令牌仅存 VM 私密文件，不放入同步文档或聊天。当前环境不启用真实 GitHub writer，不创建真实 Issue。本项是验收依赖，不要求为了旧前端测试恢复 Python 接口。

## M5 审批路径 ID

契约 `M5_GOVERNANCE_API.md` 定义决定/撤销路径为 `/approvals/{approval_id}/decision|revoke`。Java `ApprovalService` 的 `find(actor, approvalId)` 通过 `approval_record.approval_id` 查询对应 action，再执行动作。前端已按 `action.approval.approval_id` 调用，和当前实现一致。请保持路径 ID 语义为 approval_id；不需要后端改造。

## M6 Webhook 配置

当前浏览器仅展示 `GET /ops/diagnostics` 返回的项目投递状态计数。启用开关与 secret 由 Java 私有环境变量配置，后端契约没有配置读取或编辑 API，前端不展示开关状态，也不收集 secret。当前无需新增接口。

## 验收边界

第四批及本轮修复已完成本地定向合同测试、identity 测试、lint、typecheck 和生产构建，2026-11-17 已补真实 VM/BFF/浏览器记录。知识上传及引擎OOM故障已按专项验收关闭，M5多身份样本仍待交付，全量旧契约测试尚待迁移。
