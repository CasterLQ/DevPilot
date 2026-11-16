# 前后端同步状态

2026-11-07主要功能补全。后端聚合契约已由前端完成接收，Dashboard单快照和跨任务Observability/UTC趋势均已接入，240项前端检查及3个真实隔离后端浏览器场景通过，见 [补全记录](../frontend/docs/INSIGHTS_COMPLETION_EXECUTION.md)。暂无新增必需后端API；后续真实provider采集、性能和服务器验收边界见 [聚合同步](INSIGHTS_FRONTEND_BACKEND_SYNC.md)。

2026-11-07第六项部署更新。独立镜像/Compose/HTTPS/SSE与备份入口、服务端可撤销会话及生产限流/CSP已配置，实际范围见 [部署同步](DEPLOYMENT_FRONTEND_BACKEND_SYNC.md)。本机生产模式与配置校验已有证据，Docker构建/运行/卷恢复按用户安排待服务器验收；没有新增必需后端业务API。后端聚合契约已收到，下一前端批次接Dashboard单快照和跨任务观测。

2026-11-06第五项前端更新。Dashboard已复用现有授权TaskPage total/最近任务与pending审批，可观测性接真实单任务TaskView/事件和检查器。当前最小范围可用，完整跨任务趋势和原子统计缺后端聚合接口，契约请求及权限/时间/usage口径已写入 [总览观测同步](INSIGHTS_FRONTEND_BACKEND_SYNC.md)。当次门禁与实际联调边界见 [前端记录](../frontend/docs/INSIGHTS_EXECUTION.md)。

2026-11-06资源前端更新。Memory与Knowledge真实管理页面已接既有接口，分别完成持久CRUD及文档上传/本地索引/检索/删除和权限隔离联调。当前无新增必需后端适配项，具体进度与问题入口见 [资源同步](P43_RESOURCES_FRONTEND_SYNC.md)，当次验证见 [前端记录](../frontend/docs/P43_RESOURCES_EXECUTION.md)。与既有MCP子批次共同汇总当前P4.3资源核心交互，后续Dashboard/Observability和部署按各自阶段接续。

2026-11-06前端第四批更新。任务中心列表、组合筛选、日期、分页和URL详情恢复已接真实后端，工作台跳转使用服务器session。用户要求本轮精简测试，关键范围和结果见 [第四批记录](../frontend/docs/P42_BATCH4_EXECUTION.md)。目前无新增必需后端适配项，统一记录于 [第四批同步](P42_FRONTEND_BATCH4_SYNC.md)。

2026-11-06前端第三批更新。审批筛选分页、版本化决定/撤销、申请人执行控制及角色化结果核对已接真实后端。当前无新增必需后端适配项，进度与后续接口问题见 [第三批同步](P42_FRONTEND_BATCH3_SYNC.md)。前端当次门禁、治理浏览器和审查修复见 [第三批记录](../frontend/docs/P42_BATCH3_EXECUTION.md)。前端下一批接任务中心列表、组合筛选、日期与URL状态。

2026-11-06前端第二批更新。分析报告提案入口、同键恢复、完整固定快照已接真实后端。当前无新增必需后端改动，可选“申请人按源任务查本人提案”过滤建议已写 [第二批同步](P42_FRONTEND_BATCH2_SYNC.md)。当前前端门禁见 [第二批记录](../frontend/docs/P42_BATCH2_EXECUTION.md)，后续接审批与执行闭环。

2026-11-06前端MCP更新。受信任清单/发现/检查/本人终态调用历史已接入BFF、schema和页面，四个真实隔离后端+stdio浏览器场景通过。当前无新增必需后端适配项，接口问题集中写 [MCP前端同步](P43_MCP_FRONTEND_SYNC.md)，最终门禁和限制见 [前端记录](../frontend/docs/P43_MCP_EXECUTION.md)。P4.3整体仍按三个资源子批次汇总。

2026-11-06前端第一批更新。P4.2契约与统一请求层已接入，审批页迁移共享服务，补齐作用域校验、中止和409重读交互。当前未发现第一批必需的新后端适配项，后续接口问题集中补入 [前端第一批同步](P42_FRONTEND_BATCH1_SYNC.md)。当次门禁见 [前端执行记录](../frontend/docs/P42_EXECUTION.md)。

2026-11-05 P4.2更新。后端查询适配已交付，前端由另一对话接续B3治理与B4核心任务中心。本轮frontend/文件未改。新增任务lifecycle/workflow_id/时间筛选、审批execution_state与授权分页，相关121项回归和静态检查通过。完整接口与浏览器待办见 [P4.2交接](P42_BACKEND_FRONTEND_CONTRACT.md)，后端证据见 [P42_EXECUTION](../backend/docs/P42_EXECUTION.md)。P4.2整阶段验收待前端，P3质量状态为未通过。下文为已有阶段记录。

更新：2026-11-05。本文件作为跨端同步入口；各端详细开发过程和验收证据由各自 docs 维护。

**当前进度为P4.0和P4.1工程范围完成，下一批P4.2。** B2/F0工作台服务器历史、刷新/重新登录、第三轮续接和三个读取入口的撤权传播已完成。前端71项测试、11个隔离后端+BFF Chromium场景及lint/build/typecheck通过，详见 [P4.1记录](../frontend/docs/P41_EXECUTION.md)。模型使用Mock和受控夹具，P3冻结质量状态为未通过。下文B1/B2数字保留其历史运行范围。

2026-11-05 前端 B2 更新：已实现既有接口支持的工作台拆分、Inspector/Markdown、URL 单任务恢复、当前页多轮和 SSE 自动重连。63项前端测试、6个真实隔离后端+BFF浏览器场景通过（明确 Mock 模型/事件夹具）。B2/F0 尚未整体验收，完整持久会话历史待后端 API。请求/返回、权限、排序分页和文件所有权见 [B2 历史 API 请求](B2_HISTORY_API_REQUEST.md)，本前端批次未修改后端源码/P3/用户数据。详细证据见 [B2 执行记录](../frontend/docs/B2_EXECUTION.md)。


## P4 当前安排（2026-11-05）

P4.0三个历史GET已完成后端范围验收，P4.1已完成B2/F0工程闭环。下一批接续P4.2/B3治理与任务管理，再按计划推进单机Compose新环境复现。阶段范围见 [P4计划](P4_PHASE_PLAN.md)，接续见 [P4入口](P4_NEXT_HANDOFF.md)。

P3已完成基线、评估实验及本地修复，但冻结质量验收仍未通过，具体问题见[P3交接](../backend/docs/P33_LOCAL_FIX_HANDOFF.md)。产品工程推进时继续保留此限制。

## 当前对接基线

后端 P2.0–P2.6 当前约定范围已整体验收通过，支持本地访问令牌、项目角色、治理审批/执行/恢复/取消/核对、持久事件重连和审计。依据：[后端 P2 验收](../backend/docs/P2_ACCEPTANCE.md)、[后端交接](../backend/docs/SESSION_HANDOFF.md)。

前端已完成 B1（P2 契约、身份/项目作用域、任务状态适配与 BFF 安全边界），产品闭环及浏览器验收以 [前端实施状态](../frontend/docs/IMPLEMENTATION_STATUS.md) 为准；本轮 30 项前端单元/路由测试及 typecheck/lint/build 通过，不代表真实后端浏览器联调已验收。

当前分工进入P4.2治理与任务管理。任务/会话API正式字段见 [B2契约](B2_HISTORY_API_REQUEST.md)，P4.1浏览器工程闭环已完成。Dashboard按后续范围安排。P3冻结结论为未通过，问题由 [P3交接](../backend/docs/P33_LOCAL_FIX_HANDOFF.md) 管理。

| 同步内容 | 维护入口 |
|---|---|
| 当前可用与拟新增接口 | [API 对接说明](../frontend/docs/API_INTEGRATION.md) |
| 前端对后端的能力核查 | [后端接口核查](../frontend/docs/BACKEND_AUDIT.md) |
| 前端对接顺序与依赖 | [P2 后前端实施计划](../frontend/docs/superpowers/plans/2026-11-04-frontend-p2-integration.md) |
| 后端状态、权限、SSE 约定 | [P2.5 接口与事件记录](../backend/docs/P25_EXECUTION.md) |

## 同步约定

API 路径、请求/返回字段、认证方式、错误码或 SSE 事件发生变化时，在本目录新增或更新跨端说明，链接两端实现和验收依据。明确区分“已实现”“拟新增”“已联调”“已验收”。一端自己的设计、阶段执行记录和故障分析留在该端目录。

## 文档目录调整

本次将原根目录 docs 的 21 份后端文档移入 `backend/docs/`，其中包括后端长期目标、各阶段验收和交接；3 份实际前端设计/计划移入 `frontend/docs/superpowers/`。原内部层级保留，README、跨端文档链接和脚本路径已适配。根目录 `artifacts/` 的历史验收清单、备份和哈希不回写，原路径按产物生成时的目录解释。


## P4.3 Memory后端交付（2026-11-06）

Memory第一个资源子批次后端范围已完成。GET memories增加q/kind/limit/offset，原memories字段保留，未传limit沿用完整列表。CRUD复用原存储，并增加提取后及SDK写入前授权复核。

81项相关回归、Ruff、107文件格式与锁文件检查通过，真实隔离HTTP覆盖持久CRUD及新app读取。前端另对话接续，字段与验收步骤见 [Memory契约](P43_MEMORY_API_CONTRACT.md)。当前对话未写入frontend/，保留其并行成果。P4.3下一后端子批次为Knowledge，P3冻结质量状态为未通过。


## Knowledge后端交付（2026-11-06）

P4.3第二个资源子批次Knowledge后端范围完成。7个文档/索引/检索路由和knowledge.read/write已注册。JSON上传UTF-8 MD/TXT、64KiB限制、项目共享授权、持久job、失败/中断恢复识别与跨进程互斥均有验证。相关88项测试通过、2项symlink权限跳过，本轮恢复4项定向复验和静态检查通过。

前端由独立对话按 [Knowledge契约](P43_KNOWLEDGE_API_CONTRACT.md) 接入BFF、service/schema及浏览器闭环，当前后端对话未写入frontend/。执行证据见 [Knowledge记录](../backend/docs/P43_KNOWLEDGE_EXECUTION.md)。下一后端子批次为受信任MCP只读管理，P3质量状态为未通过。


## 受信任MCP后端交付（2026-11-06）

MCP第三个资源子批次已交付。GET servers、GET tools、POST check、GET calls实际可用，安全概要、真实stdio发现、按用户项目持久检查及本人绑定终态事件分页可直接接入。具体字段、角色和健康/历史口径见 [MCP契约](P43_MCP_API_CONTRACT.md)。

83项相关回归、Ruff/114文件格式/锁文件检查通过。协议发现检查使用空远端token，模型调用费用及真实外部写入为0。源码修复覆盖初始化阶段取消清理，真实stdio反例验证连接关闭。过程见 [MCP记录](../backend/docs/P43_MCP_EXECUTION.md)。

三个资源后端子批次均已有共同契约，独立前端对话接续资源界面/BFF/schema及浏览器验收。本后端批次未写入frontend/，保留前端并行成果和其原有完成标记。P4.3整体及部署证据按跨端实际结果汇总，P3质量状态为未通过。
