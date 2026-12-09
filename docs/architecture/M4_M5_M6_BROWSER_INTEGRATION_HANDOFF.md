# M4/M5/M6 前端浏览器联调交接

更新时间：2026-11-17

最新结果：MyBatis迁移后11组真实浏览器联调已通过，覆盖登录、知识上传/新文档检索、记忆版本、任务/报告/刷新、取消、删除及退出失效，见[最终联调记录](execution/FINAL_INTEGRATION_20261117.md)。审批页面遵循当前禁写能力；审批状态流转复用同镜像的隔离HTTP夹具证据，不代表新增真实GitHub写入或付费模型验收。

Java持久层已按两阶段迁入MyBatis-Plus Mapper，公共API、认证、分页、SSE及前端DTO沿用现有契约，前端无需为数据访问实现改动。后端迁移复验及实际部署版本见[第二批记录](execution/MYBATIS_PHASE2_20261117.md)。浏览器点击联调仍按本文件执行。

## 本次目标

在当前 M6 Java 控制面和已适配 M4/M5/M6 的前端之间完成真实浏览器联调，核对页面展示、权限边界、服务端状态和跨模块流程。M4/M5/M6 前端本地测试通过不等于 VM 浏览器验收完成；本交接仅用于联调，不授权真实模型调用、GitHub Webhook 投递或 GitHub Issue 写入。

## 环境与连接

- 前端：本机 `http://localhost:3000`。
- Java 控制面：VM `192.168.88.128` 的回环 `38080`，本机 SSH 转发后通过 `http://127.0.0.1:38080` 访问。Python 引擎 `38081` 不需要由浏览器直接访问。
- VM Compose 项目：`devpilot-m1-20261116`，部署目录 `/home/lqtoday/devpilot-m1-20261116`。当前 Java 控制面和 Python 引擎健康；M6 主环境共 10 个容器运行。
- 如果 SSH 转发已关闭，在本机另开终端运行：

  ```powershell
  ssh -N -L 38080:127.0.0.1:38080 lqtoday@192.168.88.128
  ```

- 前端服务端配置应为 `BACKEND_INTERNAL_URL=http://127.0.0.1:38080`。用前端 `/api/ready` 返回 `{"status":"ready"}` 检查 BFF 到 Java 的连接。
- 登录需要个人业务访问令牌。VM 文件 `/home/lqtoday/devpilot-m1-20261116/deploy/m1/runtime/credentials.json` 中 `access_token` 对应初始 `operator` 身份；文件还包含数据库及引擎内部凭据，不能复制或上传整个文件。不要把访问令牌、Cookie、CSRF token、服务令牌或密钥写进联调日志、截图或缺陷单。
- VM 上 Java/Python 只绑定回环，不要为浏览器验收开放新宿主端口。浏览器请求经前端 BFF 访问 Java；不要让浏览器直连 Python。

## 联调顺序与通过条件

### M4：身份、任务、报告与资源

1. 使用分配的业务访问令牌登录；确认 `/me` 身份、项目、角色和 capabilities 与页面可用功能一致，退出后会话失效。项目切换后不得继续展示或请求旧项目数据。
2. 在当前项目提交一个明确标注使用 mock provider 的分析任务。确认创建请求只提交一次；任务生命周期、SSE 事件、任务详情和最终报告来自真实 Java API。
3. 刷新或中断 SSE 后，使用 `Last-Event-ID` 补读并去重；SSE 正常断开后继续轮询/重连，不得误判任务失败。对照任务列表、会话历史、报告中的 `outcome` 与 `task_completed`，不要只根据 `lifecycle=SUCCEEDED` 显示业务成功。
4. Knowledge：上传小型 UTF-8 `.md` 文档，等待 job 终态后检索，再删除并等待索引发布；验证处理中显示 blocked/不可检索、失败不覆盖旧索引、重复请求幂等。
5. Memory：创建/更新/删除显式事实，验证版本冲突要求重新读取和用户确认；不能把 task episode 当成可编辑事实。
6. MCP：读取固定只读服务器、执行工具发现或获准的检查，并查看本次任务实际终态历史。HTTP 200 时仍需读取 `status`；工具发现不代表真实远程 GitHub 已连通。
7. 验证 READER、跨项目和无权操作的拒绝行为；确认错误不会残留上一个身份/项目的页面数据。

### M5：审批和治理动作

1. 仅从符合条件的成功分析报告创建动作；确认预览来自服务端，完整显示仓库、标题、正文、证据、风险、content hash、来源 hash、版本和过期时间。
2. 用不同的有权审批身份检查批准/拒绝、撤销、版本/hash 冲突刷新、申请人继续/取消和只读核对；本人不能自批。验证幂等重放不会创建重复动作。
3. 当前部署 `governance_backend=true`，但 `governance/github_writer=false`，真实 writer 默认关闭。可验收预览、审批记录、授权拒绝及隔离 fixture 的状态转换；不要以真实 GitHub Issue 是否创建作为本次通过条件，不要尝试启用 writer。
4. 对 `DISPATCHING/UNKNOWN` 只做只读核对，不重发 POST；页面应明确展示远端结果待核对，而非“失败可重试”或“已撤销”。

### M6：配额、Webhook 统计与诊断

1. 验证项目配额页面读取 `GET /api/v1/quota?project_id=...` 的 UTC 日期、tenant/project bucket、已计费或保留量、剩余额度和 RESERVED/UNKNOWN/SETTLED 计数。UNKNOWN 是保留量，不是 0 用量或自动退款；429/503 应显示真实拒绝状态。
2. 以 ADMIN 打开项目诊断并核对任务/Outbox、执行租约、配额结算和 Webhook 投递计数；以 READER 验证 403/隐藏入口和无陈旧缓存。DLQ 项目归属不可知时 `null` 应保持“未知”，不能显示为 0。
3. Webhook 开关和 secret 是 VM 私有配置，不属于浏览器配置功能。当前 webhook 默认关闭；本轮不发送真实 GitHub delivery，也不把历史 fixture 计数说成真实 GitHub 流量。

## 当前后端证据与限制

- M6 服务验收的 13 组门禁通过；手动与 Webhook fixture 任务经过真实 RabbitMQ、Python/Agno、MySQL/HTTP 和额度预留/结算流程。模型 provider 与仓库快照使用 mock，因此不是真实模型语义或 GitHub 联调。
- M4 任务流与资源模块已有前端/VM 浏览器记录；M5/M6 前端第四批尚无本次 VM 浏览器联调记录，本交接的主要新增验收范围在此。
- Webhook 入口目前只验证了本地签名请求和可信映射链；GitHub App 注册、公网 HTTPS 和真实 delivery 未完成。Quota 仅 UTC 自然日准入，并非精确账单；无记录的预留请求可能留下需人工核对的 PENDING 项；DLQ 目前只读统计，不提供自动重投。
- P3 冻结语义验收仍未通过，与 M4/M5/M6 的接口及浏览器联调分开记录。

## 本机联调记录（2026-11-17）

### 登录前问题及登录结果

- 前端运行于 `http://localhost:3000`，显式固定 `APP_ORIGIN=http://localhost:3000`、`BACKEND_INTERNAL_URL=http://127.0.0.1:38080`。SSH 转发进程存在，Java readiness 返回 UP，前端 `/api/ready` 返回 200。
- 第一次从 `0.0.0.0:3000` 访问时出现 `error=origin`，原因为开发服务来源不一致。使用固定 `localhost` 后来源校验通过。
- 操作者随后在浏览器登录成功。当前身份为 `local/operator`，可见项目 `devpilot`、`m4-4240eba9c9`、`m4-45bd008b96`、`m4-f3de7a6b1a`、`m6-native-5f8bcbef45` 均显示 ADMIN。令牌未被联调者读取或记录。
- 部署能力由页面报告为研发分析、知识库、长期记忆、只读 MCP 已启用；治理和 GitHub 写入未启用。此前登录失败时未认证请求得到的 401 属于预期拒绝，不作为登录后能力证据。

### M4 只读页面检查

- Dashboard 的真实统计：当前项目本人任务 57；`task_completed=true` 28；FAILED 19；创建到终态平均 7454 ms（54 个样本，含排队）；实际输入/输出 token 未采集，已报告用量请求 0、缺失 5。
- Agent 工作台从服务器回填了 56 页中的第 1 页会话记录。选中的既有会话载入用户/助手消息、来源引用与任务执行轨迹。检查器显示 22 条持久化事件（accepted、started、agent/tool lifecycle、context_prepared、report_ready、finished），终态 `outcome=completed` 且 `task_completed=true`；轨迹包含 Memory、Research、Reviewer、EvidenceVerifier 和知识来源。该次既有任务没有重新提交。
- 该会话中可见的报告标题为“项目知识回答（离线模板）”，内容描述使用 mock/离线模板；此前同一既有任务的报告 API 也返回 `model_provider=mock`。因此可以确认事件及会话历史回填，不应把该报告当作真实模型语义验收。
- Knowledge 读取到已发布项目索引（配置版本 2，索引版本 `index-8ceae026-18cb-4fd6-b77e-3eb31f7dc978`）及一份 `PROJECT_OVERVIEW.md`（2736 bytes）。未上传、重建、检索、删除或创建新作业；这些写路径及作业终态本次未验收。
- Memory 返回 13 条可见记录，包含只读 `task_episode` 和 `user_preference` 记录；本次未修改或删除任何记忆。
- MCP 返回固定服务器 `project-readonly`；初轮只确认列表可读。后续完整读取更正为 1 台服务器；本人终态历史和主动发现见下方真实修复记录，不能据清单证明远端 GitHub 连通。
- Task Center 读取 57 条既有任务（此前只读验收）；未创建任务。任务取消/恢复、SSE 断线后的 Last-Event-ID 补读与去重本次没有主动触发。

### M5/M6 只读检查

- Approval Center 的门控现按账本能力开放；当前已授权项目的治理动作列表为空。`governance_backend=true` 但 `governance=false`、`github_writer=false`。没有可用动作样本，因此预览、审批、拒绝、撤销、继续/取消等状态转换及幂等冲突未验收；没有调用任何写接口。
- Diagnostics 显示任务状态 FAILED 19、SUCCEEDED 30、CANCELLED 5、QUEUED 3；控制 Outbox SENT 62（最高重试 1）；当前项目无可见 Webhook 投递记录；DLQ 项目消息数为“未提供”，按未知处理。租户已计费或保留 295008、剩余 9704992；项目已计费或保留 224768、剩余 775232；未知预留策略为 `retain_reservation_no_automatic_refund`。
- 配额路由在页面显示 UTC 自然日准入用量；上述真实额度也在诊断页返回。本次未制造 429/503，也未验证额度耗尽提示。
- 未触发真实模型、Webhook、GitHub Issue、知识资源写入或治理写入。当前 VM 风险由操作者接受；应用仍依赖本地 VM 与 SSH 转发，不等同正式部署环境。

### 结论与待验收

- 已验证：localhost 来源校验、登录和 ADMIN 项目身份显示；Dashboard、任务历史、会话与 22 条持久化轨迹、已发布 Knowledge 索引、Memory 列表、MCP 服务器清单、M6 quota/diagnostics 的真实只读页面读取。
- 未验证：退出后的服务端会话失效、跨项目切换后的旧缓存清除、READER/越权拒绝；M4 SSE 中断与 Last-Event-ID 恢复、取消/恢复；Knowledge 上传/发布/检索/删除；Memory 冲突写路径；MCP 远端实际调用；M5 审批状态转换；配额拒绝响应。
- 本次没有新建任务、审批动作、文档、记忆或 MCP 调用，也没有真实模型/GitHub/Webhook 副作用。页面可读与 API 成功不代表所有交互已完成端到端验收。

## 后续真实修复与联调（2026-11-17）

用户要求真实修复后，本轮进一步执行少量隔离资源操作和 mock 分析。以下结果补充并更新前述只读轮次的“未验证”状态；不是付费模型或真实 GitHub 写入授权。

- 已修复任务 GET/SSE 的短暂故障恢复和 Retry-After、提交后重复提问、Java SUCCEEDED 报告的治理入口连线、审批请求在项目/动作切换时取消及晚到回写、撤权后的快照清理、审批有效期和 PREPARED 状态门控。
- 三轮真实 Java/Agno mock 会话：第一轮中断后恢复 36 条事件；独立 BFF 验证 Last-Event-ID：5+31=36，无重叠、顺序完全一致；第二轮 SUCCEEDED；第三轮创建后立即取消，终态 CANCELLED、task_completed=false。刷新后完整显示三轮且无重复提问。
- 临时项目事实通过创建、更新、真实 409 版本冲突、读取最新后再次显式确认；跨项目切换未泄漏该事实。临时事实最终已删除并复读确认不可见。
- Knowledge 上传发布成功、文档内容读取 200；新文档稳定检索未通过：唯一词查询遇到 503 ENGINE_UNAVAILABLE，确认 engine 容器 OOMKilled=true/exit137/restart_policy=no。仅恢复该容器，后续既有文档读取 200。临时文档 DELETE 作业 SUCCEEDED、blocked=false。需后端处理稳定搜索，详见 [同步项](M4_FRONTEND_BACKEND_SYNC.md)。
- MCP 实际清单为 1 台 project-readonly；主动发现返回 6 个只读工具、967 ms，GitHub 仓库未配置。终态历史显示 20 条真实记录，包含本轮任务的本地只读工具调用。
- 独立会话退出返回 200，旧 Cookie 重放 `/api/session/me` 为 401。浏览器工作会话保留。
- 本轮相关 83 项定向测试、typecheck/lint/build 通过；全量 250 项中 164 通过、86 项旧契约测试失败，未隐藏失败。详细文件及检查边界见 [修复执行记录](../../frontend/docs/M4_M5_M6_FIX_EXECUTION_20261117.md)。
- 尚未关闭：知识新文档稳定检索、M5 不同身份审批状态转换、当前环境 READER 真实浏览器复验，以及真实模型语义。保持治理/writer 能力关闭；后端样本和角色验收依赖写入同步文档。

## 知识上传前端同步补验（2026-11-17）

当前前端使用3MiB上限及上传专属BFF传输容量，补修UTF-8 BOM原文字节保留和上传发送期间的提示。浏览器实际选择3MiB+1字节文件后正确拒绝，再上传96KiB文档，等待UPLOAD SUCCEEDED，读回全文hash一致，搜索尾部唯一词命中新文档且返回4000字符片段。临时文档已删除并发布，项目恢复可用，原有文档仍在。20项定向测试、typecheck/lint/build通过，详细证据追加在 [知识专项修复](execution/KNOWLEDGE_UPLOAD_REPAIR_20261117.md)。本轮补齐文件选择和页面闭环，3MiB边界及并发检索沿用专项真实BFF证据。

## 结果回报格式

2026-11-17 后端后续修复已部署：知识上传容量统一3MiB，原文核验与片段输出同步调整；真实BFF/服务发布与连续/并发检索无OOM通过，详情及证据见 [知识专项修复](execution/KNOWLEDGE_UPLOAD_REPAIR_20261117.md)。上述历史故障记录保留，新文档稳定检索的服务链阻塞已关闭；不替代浏览器文件选择验收，不变更M5与READER待验收范围。

请按 M4、M5、M6 分别记录通过/失败/未执行项，并附：页面/路由、角色与项目、脱敏 task/action/job ID、实际 HTTP 状态与关键响应字段、浏览器截图或录像、console/network 错误、是否使用 mock。不得附访问令牌、Cookie、CSRF 值、请求中的密钥或敏感报告正文。发现问题时注明它是前端状态呈现、BFF 转发、权限契约、后端状态还是部署连接问题，不要用静态 fixture 替代真实 API 结果。

## 对照文档

- [M4 前端交接与接口契约](M4_FRONTEND_HANDOFF.md)
- [M5 治理 API](M5_GOVERNANCE_API.md)
- [M6 配额、Webhook 与诊断 API](M6_QUOTA_WEBHOOK_API.md)
- [M4 前后端同步项](M4_FRONTEND_BACKEND_SYNC.md)
- [M6 验收记录](execution/M6_ACCEPTANCE.md)
