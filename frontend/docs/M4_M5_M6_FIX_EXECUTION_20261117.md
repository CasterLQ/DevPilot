# M4/M5/M6 真实修复与联调（2026-11-17）

本批修复现有 Java 前端调用链，使用本机 Next.js BFF 与 VM `devpilot-m1-20261116`。保留既有未提交改动，未修改 Python/Java 源码、数据库权限、模型模式或 GitHub writer 配置。

## 已修复的问题

| 问题 | 根因和修复 |
| --- | --- |
| 状态读取短暂断网后不能继续补流 | `followTaskEvents` 的首次任务 GET 在恢复循环的 try 之外。现在首次/后续状态 GET、SSE 和最终状态读取共用恢复循环；临时 429/502/503/504 和网络错误最多重试 5 次，遵守 Retry-After。401/403/404、契约/作用域错误直接停止，创建 POST 不自动重复。 |
| 提交后出现两条相同提问 | 服务端接收任务后，临时 turn 仍使用随机 ID；服务器历史返回 task ID 后同时渲染两条。现在在收到 task ID 时立即绑定临时 turn，保留提问并去重。 |
| Java 成功报告无法出现治理提案入口 | 来源校验只接受旧 `COMPLETED/completed`，且 Workspace 没有把权限传给 ChatThread。已支持 Java `SUCCEEDED` 分析任务并传递权限/拒绝回调；项目、业务完成、github 模式和证据校验保留。治理及 writer 关闭时仍不显示创建入口。 |
| 审批页切换项目/动作后旧请求仍可回写 | 审批操作原本没有传 AbortSignal，也没有绑定作用域。现在复用 `useResourceBoundary`，切换项目/角色、动作、筛选或分页时取消旧操作；晚到响应不回写旧列表缓存。 |
| 审批撤权后保留私有快照 | 原页面直接使用 React Query 留下的 data。列表、审计及写操作的 401/403/404 现在进入统一拒绝边界，隐藏快照与操作控件、清除项目查询；显式检查权限后才恢复读取。 |
| 过期或未知操作状态仍可批准 | 批准要求快照未过期、operation=PREPARED、dispatch_count=0、审批 PENDING、申请人不同于当前审批者；继续派发也校验审批状态和有效期。服务端仍是最终权限与状态校验方。 |

## 真实 VM/BFF/浏览器结果

- 本机前端 `http://localhost:3000`，固定 `APP_ORIGIN`；SSH 转发至 VM 回环 38080。`/api/ready` 返回 ready。业务身份 `local/operator`，可见项目为 ADMIN。
- 读取执行容器配置确认 `DEVPILOT_EXECUTOR_MODE=agno`、`MODEL_PROVIDER=mock`。以下新任务使用真实 Java/RabbitMQ/Agno/持久化链路，模型为 mock；没有付费模型或 GitHub 写入。
- 浏览器新建会话 `session-933e1844-86bc-4c28-a2ab-99c9adcd1bfb`：第一轮 `task-599c2f30-3952-4904-bcd1-c40c5aab074d` 中断连接后恢复，最终 36 条持久事件、SUCCEEDED。独立 BFF 订阅先读 5 条，再携带 Last-Event-ID 续读 31 条，与全量 36 条顺序完全一致且无重复。
- 同一会话第二轮 `task-71a744ba-2042-464d-a209-2dab1a5ddc06` 成功；首次取消操作与完成竞态，显示权威 SUCCEEDED，没有声称已取消。第三轮 `task-04741a5e-e515-4f5d-996a-1e9a7d03880d` 创建后立即取消，最终 CANCELLED、task_completed=false。刷新后完整回填 3 轮，每轮只显示一条提问。
- 在授权测试项目 `m4-45bd008b96`，浏览器创建临时项目事实 `frontend-fix-20261117` 并更新 v1→v2。另一独立业务会话更新到 v3 后，旧 v2 写入真实返回 409；界面禁止直接覆盖，读取最新 v3 后再次显式确认，保存 v4。切换到 devpilot 后没有显示该项目事实。最后通过 BFF 删除本轮临时事实，复读确认已不可见；既有 `output_format` 未修改。
- 浏览器上传 UTF-8 临时文档 `frontend-fix-20261117.md`（唯一词 `frontend-fix-cobalt-20261117`）。202 作业从 PENDING 到 SUCCEEDED，配置版本 3→4，出现新 knowledge_version；文档读取 200，包含唯一词。普通检索返回 2 个既有真实来源，但没有命中新文档；唯一词检索随后返回 503 ENGINE_UNAVAILABLE，不能判定新文档检索闭环通过，原因见下文。
- `project-readonly` 是清单中的 **1 台固定服务器**。主动发现成功，返回 6 个只读工具及参数 Schema，耗时 967 ms；GitHub 仓库未配置。本人终态历史显示 20 条真实记录，含本轮 mock 任务的工具记录；不代表已连接远程 GitHub。
- 独立 BFF 会话退出返回 200；继续使用同一旧 Cookie 读取 `/api/session/me` 得到 401。浏览器的工作会话保留，便于继续查看。
- 临时文档删除作业 `resource-a4238a5d-6017-480e-8249-626932bd0752` 最终 SUCCEEDED，blocked=false。仅删除本轮临时文档/事实，保留既有文档、任务和会话。清理后通过引擎读取既有 `m4-evidence.md` 返回 200。
- 浏览器截图保存于本机忽略目录 `.data/screenshots/native-session-cancel-20261117.jpg`，不包含令牌或 Cookie。三条新任务及自动生成的任务情景记忆保留为带联调说明的历史。

## 运行阻塞与后端同步

知识搜索期间 `agent-engine` 容器退出：exit_code=137、OOMKilled=true、restart_policy=no。控制面、队列和其他工作容器仍在运行；Java 真实返回 503 ENGINE_UNAVAILABLE。仅重新启动该退出的 engine 容器，没有调整资源配额、重启数据库或修改业务配置；之后文档读取恢复 200，删除作业可发布。

不能把这个问题归为前端空态，也不能用其他文档的检索结果代替新文档可检索证据。请后端复现知识发布后的首次搜索、检查引擎模型/索引加载峰值及容器内存，并交付稳定检索证据。请求详见根目录 [同步文档](../../docs/architecture/M4_FRONTEND_BACKEND_SYNC.md)。

M5 当前 capabilities 仍为 governance_backend=true、governance=false、github_writer=false，账本没有动作样本。真实审批状态转换、不同身份审批与冲突仍待隔离验收环境；本批仅针对这些前端交互修复并验证组件级受控响应。READER 的本次真实浏览器复验没有对应业务令牌，不能标记为通过。

## 检查结果

- 新增回归先复现失败，再修复通过：任务首次 GET 网络失败/临时 503、SSE Retry-After、提交消息去重、Java 来源门控/工作台入口、审批拒绝清理/晚到操作/过期状态。
- 本次相关 17 文件、83 项定向测试通过；typecheck、lint、生产 build 通过。
- 全量基线为 239 项、148 通过/91 失败；最终全量为 **250 项、164 通过/86 失败**。未跳过或删除失败测试。旧测试中的 `/devpilot/*` 路由、Python DTO、旧 roles 数组、缺少 tenant 的 query key 和 Next navigation mock 尚未完成迁移；全量结果不是绿色。
- 尚失败的文件和数量：app-shell(1)、approval-center(12)、approvals(7)、history(1)、identity-scope(1)、insights-pages(2)、insights(1)、proposal-preview(9)、session-list(1)、task-center(4)、task-operations(6)、task-queries(12)、task-stream(8)、tasks(10)、workspace-url(11)。原始测试输出与 JSON 位于本机 `.data/final-regression.log`、`.data/final-regression.json`。
- 全量运行还保留 2 条 PromiseRejectionHandledWarning；初次基线也出现了 2 个未处理 rejection，源于旧 task-stream 场景把 SSE 返回当旧任务 DTO/限流测试处理。这些没有计入定向 83 项通过的结论，不作为干净的全量结果。
- 当前闭环证据覆盖 mock 分析、会话、SSE 补读、取消、显式记忆版本冲突与隔离、Knowledge 上传/删除发布、MCP 发现及会话失效。真实模型语义、知识新文档稳定检索、M5 浏览器审批及本次 READER 拒绝仍未关闭。
