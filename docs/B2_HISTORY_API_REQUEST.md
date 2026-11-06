# B2 历史查询 API 对接请求

日期为2026-11-05。**P4.0后端接口及P4.1浏览器历史工程联调均已验收通过**。71项前端测试、11个隔离后端+BFF Chromium场景及lint/build/typecheck通过。请求字段沿用下文，当前证据见 [P4.1执行记录](../frontend/docs/P41_EXECUTION.md)。

## 文件所有权

前端维护 `frontend/` 下 UI、service/schema、BFF 白名单和端到端测试。后端已实现 `backend/src/devpilot/product_api.py`、`product_queries.py`、路由注册及 `backend/tests/test_product_api.py`；浏览器真实历史验收仍由两端联调完成后标记。

## 请求与返回

所有接口由 Bearer 主体确定 user_id；必填 `project_id`，复用 Policy 的 tasks.read 权限及服务端任务绑定。只读取当前用户在授权项目内的绑定记录，approver 不扩大他人任务/会话读取权。

- GET `/devpilot/tasks?project_id=...&limit=20&offset=0&q=...`：`{items:TaskSummary[],total,limit,offset}`。TaskSummary 至少 task_id/run_id/session_id/project_id/workflow_id/status/lifecycle/started_at/summary；按 started_at DESC、task_id DESC 稳定排序，q 可选且限制长度。
- GET `/devpilot/sessions?project_id=...&limit=20&offset=0&q=...`：`{items:SessionSummary[],total,limit,offset}`。SessionSummary 为 `{session_id,project_id,title,updated_at,task_count,last_task_id}`；title 是安全摘要，Unix 秒时间，按 updated_at DESC、session_id DESC 稳定排序。
- GET `/devpilot/sessions/{id}?project_id=...&limit=20&offset=0`：`{session_id,project_id,items:SessionTurn[],total,limit,offset}`，SessionTurn 为 `{task:TaskView,user_message:string|null}`；按任务创建时间 ASC、task_id ASC，分页可读取完整轮次。user_message 只允许同主体绑定输入的安全文本，无法可靠提供时为 null。禁止返回原生 messages/context/session 全量结构、模型系统提示及工具凭据。

limit 默认20、范围1–100，offset>=0。不存在/未绑定/跨用户/跨项目 session 统一404；无认证401；禁止客户端覆盖主体。会话只从授权绑定 runs 聚合，不能按原生 session ID 扫描或暴露旧无绑定运行。TaskView 复用现有权威结果/脱敏逻辑。

## 验收条件

后端覆盖双用户双项目、伪造 session、同名 client session、无绑定旧 session、并列时间稳定分页、撤权、秘密脱敏。前端接入后完成登录→两轮→刷新→历史列表→会话详情→继续多轮与双用户拒绝的浏览器验证。当前页面只能按已知 task ID 恢复，缺失列表不返回假历史。

## P4.0 已实现契约补充（2026-11-05）

三个 GET 均已注册到实际应用，必填 project_id（1–128 字符）。limit 默认 20、范围 1–100，offset≥0；两个列表 q 最多 200 字符，去首尾空白后做 casefold 字面子串匹配。tasks 仅搜索 task_id/脱敏 summary，sessions 仅搜索 session_id/脱敏 title；`%`、`_` 和 SQL 文本按字面处理。详情不支持 q。

- TaskSummary 精确字段：task_id、run_id、session_id、project_id、workflow_id、status、lifecycle、started_at、summary。SessionSummary 精确字段：session_id、project_id、title、updated_at、task_count、last_task_id。分页/轮次 envelope 与上文一致。
- 当前最新 attempt 的 run_id/session_id/workflow_id 与 TaskView 一致；按逻辑任务聚合，不重复计 attempt，不展示无绑定旧运行，也不将分析/发布的不同服务器会话强行合并。
- summary 来自当前授权任务最后一条持久 plan_selected 的 `summary.plan.reason`，先脱敏、规范空白，再裁剪 160 字符；无值回退 task_id。title 为最早任务的该摘要。updated_at 是授权绑定任务创建时间/持久事件时间的最大值；last_task_id 按 updated_at DESC、task_id DESC 选取。
- user_message 仅在确切绑定的原生分析工作流明确为 `devpilot-analysis` 且输入为不超过 8000 字符的字符串时返回脱敏文本；结构化输入、发布工作流或无法可靠确认的旧记录返回 null。不能据此推断该任务没有用户输入。
- TaskView 复用现有结果、状态、事件和脱敏契约，字段经白名单输出。空列表/越界页返回 200，items=[]、total 仍为符合条件的总数；不存在的会话返回 404。

| HTTP | 当前行为 |
|---|---|
| 401 | 无认证、令牌失效、账号停用 |
| 403 | 已登录但没有 tasks.read（例如仅 approver 角色）；不获得他人历史权限 |
| 404 | 未知/无权项目，不存在/未绑定/跨主体/跨项目会话，客户端伪造主体 |
| 409 | 组装期间检测到任务当前绑定变化；重新 GET，不重复 POST 任务 |
| 422 | 缺少必填 project_id、非法 limit/offset/q 等参数 |

viewer/developer 可按 tasks.read 读取自己的授权项目历史。每次请求重新检查主体状态和角色，并在读取结束前复核；不依赖客户端缓存授权。

同一读取事务内的 count/items 使用相同过滤；跨请求 offset 分页遇到新数据可能移动，未承诺全局存储快照。现代原生运行按页定点读取；旧 session blob 回退按主体/会话缓存，仍可能一次读入较大旧历史。

后端相关回归71 passed，实际持久两轮和三个GET证据见 [响应样例](../artifacts/p40-api-evidence.json)、[OpenAPI摘录](../artifacts/p40-openapi.json) 和 [后端记录](../backend/docs/P40_EXECUTION.md)。P4.1已完成服务器历史、第三轮续接、刷新/重新登录、搜索分页、输入null、跨主体/项目和三种授权拒绝入口的工程验收。当前前端71项测试与11个浏览器场景通过，证据见 [P4.1记录](../frontend/docs/P41_EXECUTION.md)。模型使用Mock和隔离夹具，P3冻结验收状态为未通过。
