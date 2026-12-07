# M4 前端第二批接入记录

更新于 2026-11-16。

## 交付

工作台与任务中心已开放新版入口，使用 Java `/api/v1` 提交任务、读取状态、报告和历史会话。

- 提交 JSON 任务，携带稳定 Idempotency-Key，接收 202 后连接 GET SSE。
- 解析 task.event 包装、task_sequence、execution、generation、阶段、工具、来源和原始 usage。按 event_id 去重，并以 Last-Event-ID 补读。
- 约 25 秒正常 EOF 持续补读，正常闭合不占用网络错误重试次数。HTTP 拒权停止连接，身份与项目切换中止旧请求。
- 报告经独立 report 接口读取，校验任务、项目及 execution 后渲染服务端 Markdown。保留结构化报告、来源、上下文、复制和导出入口。
- 会话使用 conversations 及 tasks 的 session_id 筛选。支持分页、刷新恢复、选择历史与继续多轮，按实际创建时间排列已加载轮次。
- 任务中心支持新生命周期筛选、分页、直接任务 ID、报告详情及会话跳转。筛选按当前接口支持的字段发送。
- 浏览器中断与后端取消均有明确入口。取消读取 Java 的权威状态，CANCEL_REQUESTED 保持活动状态，等待 CANCELLED 或实际终态。
- 提交结果未确认时保存本标签页的原请求与幂等键。刷新后可显式核对同一请求，接受任务 ID 后清理意图，退出及身份切换清理浏览器记录。
- SUCCEEDED、outcome 与 task_completed 分别判断，证据不足和需要补充信息单独展示，event_coverage=gap 显示轨迹缺口。

联调发现长轨迹撑高整个工作台，输入区难以到达。现已约束对话高度，桌面三列分别滚动，报告和事件增长时输入区保持可见。沿用现有明暗主题与手机标签布局。

## 实际虚拟机联调

连接用户提供的 `192.168.88.128`，Java 通过仅客户端回环的 SSH 转发访问。读取运行环境确认 model_mode=mock，Java、Python、MySQL、Redis、RabbitMQ 及执行/资源角色处于运行状态。

一个真实浏览器流程完成以下操作，重跑复用已记录的任务 ID。

| 场景 | 实际结果 |
| --- | --- |
| 登录、身份和 CSRF | Java Redis 会话，读取 local/operator 与真实授权项目，缺 CSRF 的变更返回 403 |
| 分析与执行轨迹 | 从工作台创建分析，真实 Java/队列/Python/Agno 流程发布报告，展示阶段、工具、来源及上下文 |
| 中断与补读 | 浏览器停止后显式恢复，观察带 Last-Event-ID 的真实 GET，请求与事件按任务绑定 |
| 多轮与历史 | 第二轮携带服务端 session_id，两轮均完成，刷新读回两条输入与报告 |
| 任务中心 | 状态筛选、任务详情、项目切换后清理选中任务 |
| 后端取消 | 新分析提交后发出取消，Java 状态收敛到 CANCELLED |
| 提交响应丢失 | 后端真实接受后故意丢弃该响应，刷新后显式重试相同 key，返回原 task_id，任务计数不增加 |
| 退出 | Java 退出完成，旧 Cookie 重放返回 401 |
| READER | 另建本批只读测试身份，输入和提交禁用，读取其他用户私有任务及未授权项目返回 404 |
| 响应式 | 桌面输入区保持视口内，390px 工作台和任务中心无水平溢出 |

共创建 4 个逻辑任务，保留其真实任务和会话记录供核对。

| 用途 | task_id | lifecycle / outcome |
| --- | --- | --- |
| 首轮分析 | task-11e2a409-c161-46b8-8950-ca049660925d | SUCCEEDED / completed |
| 同会话续聊 | task-0aef2452-b858-49ee-8aaa-6dd89cdf7967 | SUCCEEDED / completed |
| 取消 | task-9e86c2e7-28cc-4963-9061-a3a974b134fc | CANCELLED / execution_error |
| 响应丢失核对 | task-9d9a9d74-4d1e-4d54-9662-257a8b241f7d | SUCCEEDED / completed |

三份已发布报告使用 mock，分别记录 5、6、5 次模型准入。上述结果验证工程流程，分析内容采用离线模型。当前 Java 单实例参与本次浏览器验收，Java 跨实例行为沿用后端既有证据。

## 定向检查

6 个测试文件、19 项检查通过，其中新增 5 项针对新任务协议，复用第一批会话与 BFF 检查。覆盖超过五次正常 SSE 闭合、游标与去重、稳定幂等键、拒权停止、独立报告读取及原生取消 DTO。typecheck、lint、生产 build 通过。

首次检查发现新增意图引用在 render 中读取以及临时构建目录被 ESLint 扫描，已改为 state 展示意图状态并排除生成目录。真实退出时发现身份查询在清理中重新发起，已在登录页停用身份查询后清理缓存，重新完成退出与重放验证。

日志、脱敏任务结果及截图位于忽略目录 `artifacts/m4-frontend-batch2/`。临时 READER 身份与凭据在验收后停用，临时本机令牌文件和 SSH 转发在收尾移除。

## 下一批

继续接入 Knowledge 作业生命周期、Memory 版本操作、MCP 和基础 insights。当前前端只请求新接口支持的任务状态、session_id 和分页。旧关键词、工作流、时间筛选，以及会话标题，需要对应服务端字段支持后再恢复。共享进度见 [M4 前端进度](../../docs/architecture/M4_FRONTEND_PROGRESS.md)。
