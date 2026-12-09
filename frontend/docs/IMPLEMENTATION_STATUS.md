# 实施状态与验收边界

## 2026-11-17 会话删除

会话列表新增删除按钮与确认框，接入Java `DELETE /api/v1/conversations/{sessionId}?project_id=...`。服务端软删除后刷新列表/分页持续生效，删除当前会话会清理对话视图、缓存、URL、事件连接和关联待确认续聊。任务中心保留任务/报告，后台任务继续运行。VM真实BFF验证会话/CSRF、本人/跨项目/跨租户隔离、重复删除、分页隐藏、续聊拒绝和READER本人删除通过，夹具为独立合成SQL记录，模型调用为0。前端相关17项、typecheck/lint和生产构建通过。本次采用组件交互及真实BFF验证，浏览器点击截图尚未单独执行。

## 2026-11-17 知识上传前端同步及浏览器补验

已核对3MiB容量、上传专属BFF请求上限及禁用原因，并补修UTF-8 BOM原文字节保留、请求发送期间的忙碌提示。浏览器拒绝3MiB+1字节文件，完成96KiB文档上传→SUCCEEDED→全文hash一致→尾部唯一词命中→删除发布的真实VM闭环。临时文档已清理，项目文件选择恢复可用。本轮20项定向测试、typecheck/lint/build通过。恰好3MiB及重复/并发检索沿用后端真实BFF验收，前端全量旧契约失败数量未重新评估。详见 [专项验收及前端补验](../../docs/architecture/execution/KNOWLEDGE_UPLOAD_REPAIR_20261117.md)。

## 2026-11-17 知识上传与检索专项修复

用户授权将上传扩为3MiB，已同步前端文件校验/BFF传输上限/禁用原因及Java、Python链路。VM真实BFF完成3MiB发布、全文hash、6次连续及4路并发检索，无OOM；engine峰值1018.39MiB。也修复了大JSON作业排序触发MySQL 1038的阻塞。前端相关19项、typecheck/定向lint/build通过。下文旧记录的Knowledge OOM阻塞由本次关闭；M5多身份、READER浏览器复验和86项旧契约测试失败仍保留。见 [专项验收](../../docs/architecture/execution/KNOWLEDGE_UPLOAD_REPAIR_20261117.md)。

## 2026-11-17 Java 前端真实修复

已修复任务 GET/SSE 恢复与 Retry-After、提交后重复提问、Java 成功报告的治理入口、审批撤权快照清理和切换后的晚到写回、审批有效期/操作状态门控。真实 VM 浏览器完成三轮 mock 会话、中断补读、取消、记忆创建/版本冲突/项目隔离、Knowledge 上传与删除发布、MCP 发现；独立旧会话重放返回 401。相关 83 项测试及 typecheck/lint/build 通过；全量 250 项仍有 86 项旧契约测试失败。Knowledge 搜索遇到 engine OOMKilled（137、restart_policy=no），已恢复该容器，后端稳定检索和 M5 多身份浏览器审批仍需验收。详见 [本批修复记录](M4_M5_M6_FIX_EXECUTION_20261117.md) 与 [共享交接](../../docs/architecture/M4_M5_M6_BROWSER_INTEGRATION_HANDOFF.md)。

## 2026-11-16 Java 新架构第四批

M5 治理动作账本、完整审批快照、审批版本/hash 决定与撤销、动作继续/取消/只读核对和审计已接入；工作台提案入口使用源任务 ID 与幂等键。M6 Token 配额和 ADMIN 诊断接真实 API，展示 Webhook 投递计数并保留 DLQ 未知归属。定向合同/identity 测试、typecheck、lint、build 通过；未做 VM 浏览器联调。详见 [第四批记录](M4_BATCH4_EXECUTION.md) 与 [后端同步项](../../docs/architecture/M4_FRONTEND_BACKEND_SYNC.md)。

## 2026-11-16 Java 新架构第三批

Knowledge 发布作业与文档操作、Memory 显式事实与版本冲突、MCP 发现/检查/终态历史、Dashboard 和基础 Observability 已接真实 Java 接口。虚拟机浏览器完成资源闭环、跨项目隔离与 READER 拒绝，模型配置为 mock。47 项定向检查及 typecheck/lint/build 通过，本机生产启动被自动审批策略阻止。临时项目和身份已停用，详见 [第三批记录](M4_BATCH3_EXECUTION.md)。第四批接治理、配额、Webhook 和诊断，同时修正已记录的登出提示竞态。

## 2026-11-16 Java 新架构第二批

任务提交、持久 SSE 补读、独立报告、多轮会话、刷新历史、分析取消和任务中心已接真实 Java 接口。VM 浏览器完成登录/退出重放、流中断/恢复、两轮续聊、状态筛选、响应丢失幂等核对及 READER/跨项目拒绝，模型使用 mock。19 项相关检查和 typecheck/lint/build 通过，见 [第二批记录](M4_BATCH2_EXECUTION.md)。后续接资源与基础 insights。

## 2026-11-16 Java 新架构第一批

身份、Java Redis 会话、CSRF、同源 BFF、新角色和 capabilities 已完成代码接入，16 项定向检查及 typecheck/lint/build 通过。首页与设置展示真实身份，其他模块按后续批次迁移并显示接入状态。真实 VM 浏览器联调待连接入口，详见 [第一批记录](M4_BATCH1_EXECUTION.md)，后端协作见 [共享进度](../../docs/architecture/M4_FRONTEND_PROGRESS.md)。以下均为旧架构阶段记录。

## 2026-11-08 侧栏布局修复

r4已上线：桌面侧栏限制到视口高度，设置与身份保持底部，导航在矮屏独立滚动。实际长页面滚动、480px矮屏及390px移动抽屉验证通过，只更新前端。见 [修复记录](SIDEBAR_LAYOUT_FIX.md)。

## 2026-11-08 明暗主题与使用内容

默认浅色、登录/顶栏切换与设备偏好持久化已上线 r3；新增 Dashboard 使用入口、只填入不执行的三类任务模板、工作台引导和真实账户/角色设置。使用指南与产品概览已上传真实知识库并完成索引。当前 243 项前端检查、lint、typecheck、Linux 构建及 8 项运维检查通过；本机两个真实隔离后端浏览器场景通过，公网补充验收见 [本批记录](THEME_CONTENT_EXECUTION.md)。本批只替换前端容器，原后端运行不变，没有付费任务或 GitHub 写入。

## 2026-11-08 云部署实际结果

网站 https://devpilot.lqtoday.top 已上线。Linux前后端独立镜像、HTTPS/续期、真实DeepSeek和用户指定私有测试仓库只读链路通过；240项前端检查、8项Linux运维检查及3个公网浏览器场景通过。停写归档40文件全hash恢复、恢复授权历史、受限镜像回退、前端重启会话和退出重放拒绝均已实测，现有数据库继续独立运行。见 [云验收](../../docs/CLOUD_DEPLOYMENT_EXECUTION.md) 与 [运维](../../docs/CLOUD_SERVER_OPERATIONS.md)。未执行GitHub写入、整机重启、生产压测或离机容灾；P3质量仍按独立协议管理。下文为历史阶段范围。

更新于2026-11-07。**B1及B2完成，P4.1/F0工作台工程范围验收通过，P4.2治理与任务中心核心能力、P4.3 Memory/Knowledge/MCP资源核心交互已接入。第六项部署配置及本机生产验证已推进，服务器容器验收待后续。F1–F3按各批次范围验收。**

## 主要功能补全：Dashboard聚合与跨任务观测

已接后端正式聚合契约，Dashboard单快照、全生命周期、授权审批范围和近期任务已替换原独立统计；Observability新增跨任务指标、采样覆盖、三类独立耗时、UTC图表/明细和工作流/时间组合筛选。保留单任务轨迹、真实工具及来源；null与0、完成态与业务成功、角色与provider请求均分别表达。

当前240项前端检查、3个真实隔离后端浏览器场景，以及lint/build/typecheck通过；两项审查问题已补反例修复。详情见 [补全记录](INSIGHTS_COMPLETION_EXECUTION.md)。当前没有必需后端新增API，后续采集和性能边界见 [同步](../../docs/INSIGHTS_FRONTEND_BACKEND_SYNC.md)。密码/企业SSO与实际provider计费未实现；容器上线仍待服务器验收。

## 第六项，部署准备与会话强化

独立Dockerfiles、Compose、HTTPS/SSE Nginx、文件凭据、可选worker与三个持久卷已配置。Web会话改为可撤销服务端SQLite记录，浏览器只持随机ID；增加生产限流、nonce CSP与健康/就绪检查。停写备份/校验/空目标恢复入口和服务器启动教程已交付，未改既有Python业务。

当前232项前端检查、3项归档边界检查及lint/build/typecheck通过；本机HTTPS standalone双进程/真实隔离后端验证旧ID退出重放拒绝、SSE及持久任务，另复用1个多轮工作台回归。用户明确容器在服务器后续验收，因此没有实际镜像构建、容器运行或卷恢复结果。完整边界见 [执行记录](DEPLOYMENT_EXECUTION.md)，启动见 [部署教程](../../deploy/README.md)，后端协调见 [共享同步](../../docs/DEPLOYMENT_FRONTEND_BACKEND_SYNC.md)。

后端新Dashboard/跨任务观测聚合契约现已完成前端接入；下面第五项的接口等待描述是当时记录，不再要求后端重复适配。

## 第五项，总览与单任务观测

总览已接当前授权任务计数、时间范围、最近8条记录和可见pending审批。可观测性已接授权列表、任务URL、活动详情读取及真实持久检查器，展示去重事件、工具终态、独立角色耗时和usage字段覆盖，缺失值保持未采集。

当前228项前端检查、9个总览/观测/任务/治理浏览器场景及lint/build/typecheck通过，接口范围见 [第五项执行记录](INSIGHTS_EXECUTION.md)。跨任务趋势、原子聚合及provider调用覆盖仍待后端适配，已明确记录 [接口请求](../../docs/INSIGHTS_FRONTEND_BACKEND_SYNC.md)，该部分尚未作为已实现功能。新增4项关键检查与2个真实隔离后端浏览器场景，复用既有任务/治理回归。

## P4.3 Memory 与 Knowledge

Memory已接统一项目、捕获、搜索/scope/kind与分页、编辑/删除确认和真实来源/时间/版本。Knowledge已由占位页替换为文档列表、严格UTF-8 MD/TXT上传、持久索引job、整体重建、证据检索与删除。两资源复用请求中止和权限边界，拒权后重查保持遮蔽至实际GET成功。

新增8项关键契约/组件检查和4个真实隔离后端+BFF浏览器场景，当前224项前端检查与资源/MCP共8个浏览器场景通过。Memory验证持久CRUD及隔离，Knowledge实际运行本地FastEmbed/LanceDB索引和检索。付费模型调用与真实GitHub写入为0。当前门禁及独立审查见 [资源执行记录](P43_RESOURCES_EXECUTION.md)，后端需求见 [资源共享同步](../../docs/P43_RESOURCES_FRONTEND_SYNC.md)，目前无新增必需适配项。MCP原有范围继续见下文，生产部署和模型语义验收按对应阶段管理。

## P4.2 第四批

任务中心已接本人授权 TaskPage，支持搜索、生命周期、工作流、创建时间及分页。时间按本地输入转 Unix 秒，URL 保存筛选、页码和选中任务。详情读取权威业务结果与事件，通过服务器 session_id 跳转工作台，治理任务复用第三批执行控制。侧栏和页内项目选择同步 URL，授权拒绝清理列表和详情，409有界重读，422保留条件。

按用户要求仅新增4项关键检查和2个浏览器场景，复用既有验证。当前实现、审查及当次结果见 [第四批记录](P42_BATCH4_EXECUTION.md)，后端需求统一见 [第四批同步](../../docs/P42_FRONTEND_BATCH4_SYNC.md)，目前无新增必需适配项。当前TaskCenter核心范围完成，其他产品模块和部署按各自阶段推进。

## P4.2 第三批

审批中心已接六种 guard 筛选和授权分页，支持固定快照、当前版本决定/撤销及冲突后重新核对。申请人接真实恢复、取消和只读核对，审批人消费安全预览，活动详情每5秒读取，终态与授权拒绝停止。结果区展示业务失败原因、账本成功和晚到取消。独立审查发现的项目缓存残留、任务父层私有结果残留及审批人取消竞态提示缺失，均补反例修复。

212项前端测试及 lint/build/typecheck 通过，25个浏览器场景通过，其中治理5场景。历史全量回归的当次结果见 [第三批执行记录](P42_BATCH3_EXECUTION.md)。联调使用隔离真实后端、合成源报告、Mock模型和本机HTTP夹具，真实GitHub写入为0。当前无新增必需后端适配，进度统一写 [第三批同步](../../docs/P42_FRONTEND_BATCH3_SYNC.md)。下一批为任务中心列表、筛选、日期和URL状态。

## P4.2 第二批

工作台已完成GitHub报告的首项合法问题可创建治理提案，提交前核对已有授权动作。创建携带同一Idempotency-Key，处理双击、响应丢失、刷新和重新登录恢复。固定快照完整展示后端正文、仓库、证据、风险、hash、期限、双版本和关联ID，弹层支持键盘与焦点返回、390px布局。退出/身份切换清理本地意图，授权拒绝传播到源报告/历史/身份复核。

193项前端测试和lint/build/typecheck/锁文件检查通过，20个真实隔离后端+BFF浏览器场景通过，其中5个提案场景、4个MCP场景和11个工作台场景。结果及具体验证边界见 [第二批执行记录](P42_BATCH2_EXECUTION.md)。目前无新增必需后端适配项，可选本人源提案过滤建议见 [第二批同步](../../docs/P42_FRONTEND_BATCH2_SYNC.md)。

## P4.3 MCP资源子批次

已接入受信任服务器清单、显式工具发现/检查、完整参数Schema和本人终态调用历史。支持项目选择、工具/任务筛选、分页和工作台跳转，viewer可读、developer主动检查。协议状态、配置可用与历史调用结果分别显示，旧记录明确标记来源推断。BFF采用精确方法路径，拒绝和作用域变化停止读取、清理旧内容。

当前163项前端测试及lint/build/typecheck通过，15个真实隔离后端+BFF浏览器场景通过，包括4个stdio MCP场景和11个既有工作台场景。完整过程、历史工作台回归情况和限制见 [MCP执行记录](P43_MCP_EXECUTION.md)。暂无新增必需后端适配项，问题统一写 [MCP共享同步](../../docs/P43_MCP_FRONTEND_SYNC.md)。P4.3整体按三个资源子批次汇总，P4.2后续治理/任务交互继续按原计划接续。

## P4.2 第一批

已接任务筛选/分页、审批授权分页、完整固定预览与提案/决定/撤销/治理恢复服务，补齐cancel/reconcile和任务详情的项目/对象校验。审批页消费共享契约，409重读后等待再次显式操作，授权拒绝清理受影响缓存，切身份/项目/详情及离页中止旧请求。统一请求层在处理401副作用前检查中止信号。原任务ID入口也消费查询中止信号，并更新已过时的接口说明。

本批132项前端测试、lint/build/typecheck通过，既有11个工作台浏览器场景通过。治理新增交互在本批通过组件级受控响应验证，完整治理浏览器闭环按后续批次验收。验证范围、日志现象与独立审查见 [P4.2执行记录](P42_EXECUTION.md)。第一批目前无新增必需后端适配项，后续问题写 [共享同步](../../docs/P42_FRONTEND_BATCH1_SYNC.md)。

## P4.1 当前结果

已接P4.0真实会话API，完成服务器多轮历史、任务URL补服务器session、session-only续聊、刷新及重新登录恢复、搜索/分页、null输入降级，以及身份/项目隔离。任务/列表/详情任一入口收到授权拒绝，会中止受影响读取并清理、复核关联历史。收到task ID之前的session导航也会废弃迟到回调。

最终前端71项测试和11个真实隔离后端+BFF Chromium场景通过，lint/build/typecheck通过。真实工作流两轮及第三轮续接、真实本地检索、断线GET补读均已验证。分页使用有限合成持久记录，模型使用Mock。P3冻结质量验收状态为未通过，真实模型语义复核与生产部署另行管理。完整命令、截图及审查记录见 [P4.1执行记录](P41_EXECUTION.md)。

P4.2已接任务中心核心列表和详情。后文B1核查及早期表格为对应时间的开发记录，其中会话历史依赖与B2状态以本节为准。

## B1 实施结果

B1（P2 契约、身份、状态与 BFF 边界）已完成本轮前端工程验收：运行时 schema/TaskView/CancelResponse/核对 union 已接入；SSE 与 GET 共用事件适配并保留 sequence、attempt、usage、source_refs、actor 摘要和 result；项目切换/身份失效会清理缓存并中止注册流，工作台忽略旧身份/项目的晚到回调；退出入口清除浏览器会话和查询缓存。

BFF 当前使用配置的 `APP_ORIGIN` 校验来源，生产未配置时拒绝写入；代理路径和方法白名单、1 MiB JSON 上限、登录表单 4 KiB 上限、上游超时、错误脱敏、401 Cookie 清除、同源 Location 转换均已实现。退出目前只清除加密 Bearer Cookie，不撤销后端业务令牌，也不是可撤销服务端 Web session；该生产会话能力仍留在 B8。

本轮验证：`pnpm test` 8 个文件 / 30 项通过；`pnpm typecheck`、`pnpm lint`、`pnpm build` 均通过。路由测试使用隔离的 fetch 响应验证 BFF 行为，不等同真实后端或浏览器端到端联调。没有运行 Playwright、真实模型、外部 GitHub 写入或生产部署验收。B2/F0 尚未开始，F0–F3 均未验收。

## P2 完成后的进度同步

后端 **P2.0–P2.6 当前约定范围整体验收通过**，以 [P2 总验收](../../backend/docs/P2_ACCEPTANCE.md) 为准。主/独立环境均273 passed、1 skipped、1 warning；双环境各13场景故障矩阵、P1离线回归与真实 GitHub 治理写入/核对/重启防重复通过。真实写入使用治理夹具，没有新的模型调用，不等于浏览器产品闭环已验收。

本轮只读核对总门禁、最终日志/清单及63个源码、13个证据 hash，均一致。未重跑后端全量测试或真实写入，未修改后端/前端业务代码及数据。P2 不再作为前端审批/恢复/取消/SSE 的缺失依赖；任务历史和资源管理产品 API 仍需最小适配。

B1 后前端当前进度见下表。新执行入口为 [P2 后前端实施计划](superpowers/plans/2026-11-04-frontend-p2-integration.md)，现有/拟新增 API 见 [接口契约](API_INTEGRATION.md)。

## 开发基线

| 领域 | 已有代码 | 待完成 |
| --- | --- | --- |
| 应用 | 独立 Next.js、React、TS strict、Tailwind、Query Provider、Zustand 项目状态、真实身份 Shell | 实际 shadcn/ui 组件、响应式验收 |
| 身份 | 用户令牌登录、/me 校验、AES-GCM HttpOnly Cookie、可信 Origin、统一 401、退出 UI/缓存清理 | 可撤销服务端 Web session、限流、部署安全验收 |
| 工作台 | 授权项目、POST SSE、ID 去重、P2 TaskView/状态适配、事件补读与 schema 校验 | 历史列表、多轮刷新恢复、自动重连、Markdown、浏览器验收 |
| 任务 | ID + 项目查询、结果和事件 | 分页/搜索/筛选、真实取消/恢复和安全重试 |
| 审批 | 列表/详情、版本化批准/拒绝、409 刷新 | 项目切换、分页、自审/过期 UI、提案/撤销、申请人恢复/取消、只读核对与真实执行结果 |
| Memory | 首个项目列表、scope、编辑/删除确认和缓存失效 | 项目切换、捕获、搜索、持久化与隔离 E2E |
| 其他产品页，历史基线 | 当时Dashboard/MCP/Knowledge/Observability/设置为能力说明页 | MCP当前已接真实管理，最新结果见本页顶部。其余按对应批次推进 |
| 部署 | standalone 构建、环境模板 | Dockerfile、联合 Compose、代理、健康检查、备份恢复及启动验证 |

此前前端开发轮最小增加了后端 /devpilot/me 及认证测试；后端 P2 交付不归为前端完成成果。B1 已正确解析取消 envelope 与 reconcile 角色 union；治理操作闭环仍属 B3。

## 此前已运行的实测（本次文档同步没有重跑）

| 执行目录/命令 | 结果 | 证明范围 |
| --- | --- | --- |
| frontend：pnpm exec next typegen | 通过 | 路由类型生成 |
| frontend：pnpm typecheck | 通过 | TS 编译检查 |
| frontend：pnpm lint | 通过 | 静态规则 |
| frontend：pnpm test（本轮） | 8 文件、30 测试通过 | 状态/契约、取消/核对 union、事件字段、身份/项目清理、BFF 无 Cookie/伪造 Origin/错误脱敏与状态码 |
| frontend：pnpm typecheck / pnpm lint / pnpm build（本轮） | 均通过 | 类型、静态规则和 Next.js standalone 生产编译 |
| frontend：pnpm build | 通过 | 生产编译，不等于功能或部署成功 |
| backend：uv run --locked pytest tests/test_auth.py -q | 14 passed | 定向认证与 /me 授权项目过滤 |
| backend：4 个 `test_governance_events.py` 指定测试 | 7 passed | 真实 API 的 SSE 全量回放、有效末尾游标、伪造/跨任务/重复游标拒绝、应用重启后补读 |

B1 时尚未执行 Playwright；B2 已增加6个真实隔离后端+BFF浏览器场景，含自动补流/权限拒绝。仍未执行真实在线模型、GitHub 副作用验收、完整后端回归、容器构建启动、依赖安全或构建产物秘密扫描。具体证明范围见 [B2 执行记录](B2_EXECUTION.md)。

## 下一批次与顺序

1. **B1：已完成。** P2 契约、身份/项目/cache、退出与会话失效、BFF 安全和状态测试通过。
2. **B2/P4.1：工程范围完成。** 服务器会话历史、搜索分页、刷新/重新登录恢复、继续多轮及三种撤权入口已有11场景浏览器验收。
3. **B3：治理闭环。** 分析→幂等提案→另一身份审批→申请人/worker恢复→只读核对/结果；覆盖拒绝零写入、撤销、unknown、迟到取消和审批人隔离。
4. **B4：任务与 Dashboard。** 完整分页/筛选/详情、真实聚合，补齐 F1。
5. **B5/B6：资源管理。** Memory 捕获与 CRUD 完整化，Knowledge 上传/索引/检索，MCP 受信任清单/发现/检查/历史；按真实能力补 F2 最小 API。
6. **B7/B8：观测与交付。** 真实指标、响应式/可访问性、生产可撤销会话/限流、独立镜像/Compose/Nginx/worker、备份恢复及总验收。

详细步骤见 [P2 后实施计划](superpowers/plans/2026-11-04-frontend-p2-integration.md)。旧 frontend-product 计划保留为初始快照；新计划沿用原 F0–F3 总范围，未完成项保持未勾选。下一步接续P4.2/B3治理与任务管理。

## 边界

- GET tasks/{id}/events 已接入手动补流和自动重连，并经隔离后端浏览器验证。事件重放不等于执行恢复，断流不等于取消。
- 治理 cancel/resume 不证明普通分析可取消/继续；批准不等于外部副作用成功。
- 当前 Cookie 是加密 bearer 封装，退出只清除 Cookie；生产身份要求尚未验收。
- 模板未写入真实业务/模型/AgentOS 凭据；构建产物秘密扫描仍需执行。
- 不通读整个后端，仅按功能阅读相关入口、契约和测试；保留数据及并行改动。
