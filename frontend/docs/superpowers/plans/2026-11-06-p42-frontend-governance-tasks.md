# P4.2 前端治理与任务中心实施计划

> 执行时使用 superpowers:executing-plans，按任务逐项实施和验收。2026-11-06四批核心范围已实施，其余批次按复选框状态接续。

**Goal** 完成前端 B3 审批治理闭环和 B4 任务中心核心交互。浏览器支持从分析结果创建提案、另一身份审批、申请人推进和查看实际结果，并接入真实任务查询、筛选和分页。

**Architecture** 沿用 Next.js App Router、同源 BFF、TanStack Query 和现有身份/项目隔离。统一运行时契约与领域服务，页面复用已有 TaskView、事件恢复和工作台会话定位。后端治理服务与查询适配由后端维护方负责。

**Tech Stack** 现有 React、TypeScript、Tailwind、Zod、Zustand、Vitest、Playwright。交互弹层按现有 shadcn/ui 配置接入可访问的 Dialog/AlertDialog。

**Spec** [P4.2 后端交接](../../../../docs/P42_BACKEND_FRONTEND_CONTRACT.md)、[P4 阶段计划](../../../../docs/P4_PHASE_PLAN.md)、[产品设计](../specs/2026-11-04-frontend-design.md)。本计划细化既有 B3 和 B4 核心任务中心范围。

## 已核对基线

2026-11-06 定向核对共享交接、P4.1/P4.2执行记录、product_api/product_queries、governance/api/approvals 和当前前端消费代码。

- P4.1记录为前端71项测试、11个隔离后端+BFF浏览器场景通过，lint/build/typecheck通过。B2/F0工作台工程范围已验收。
- P4.2后端交付任务 lifecycle/workflow_id/创建时间筛选和审批 execution_state 授权分页。既有日志为121 passed、2个既有OpenAPI warning，Ruff、106文件格式和锁文件检查通过。
- 现有审批页仅实现基础列表/详情/决定，使用页面私有类型。任务中心仍按ID查询。服务层已有 cancel envelope 和 reconcile union，待补提案、撤销、执行恢复及完整预览校验。
- 当前核对采用源码和已有日志。执行批次需重新运行基线验证并保存当次证据。

## Global Constraints

- 本批业务修改范围为 frontend/，共享接口问题与联调进度写 root/docs。对后端的具体问题通过共同契约记录并交后端维护方处理。
- 保留当前无HEAD工作区，执行前保存本批目标文件快照和hash，按所有权核对变更。
- 项目角色和资源归属以服务端为准，UI能力由身份、项目、所有者、工作流和当前状态推导。
- 审批人使用必要 ActionPreview。申请人私有 TaskView、session、trace 的读取继续遵守现有授权。
- 所有写操作由用户明确触发。创建提案使用幂等键，批准与撤销使用最新 version。状态冲突进入重新读取和人工复核。
- unknown/dispatching提供只读核对，late_cancel与外部成功结果并列展示。TaskSummary仅含摘要状态，业务完成判断使用详情字段。
- 浏览器身份、项目或详情切换时，中止旧查询/流并废弃晚到响应。授权拒绝同步清理受影响列表、详情和操作状态。
- 前端联调复用已交付后端及现有隔离测试host。测试代码和夹具维护在frontend/tests与frontend/e2e，按现有启动入口驱动治理服务和测试transport。后端接口缺口通过共享文档交后端维护方处理。
- 真实外部写入须有具体动作的完整预览及授权记录。
- Dashboard统计、资源管理和部署继续按P4后续批次排期。

## Review Focus

1. 提案已创建而响应丢失或刷新页面时，用户重试仍定位同一明确意图，避免重复动作。
2. 批准请求发出后切换对象/项目，晚到结果只能影响原授权对象，当前详情保持一致。
3. 服务端返回200但业务失败、native PAUSED但业务已完成、late_cancel成功等组合均能准确展示。
4. 翻页或刷新期间发生撤权、状态变化、记录增删时，count、页内容与私有缓存遵循最新授权结果。
5. 审批人进行核对时仅渲染预览，浏览器请求记录和界面都满足私有字段裁剪边界。

## 文件职责

| 文件 | 工作 |
|---|---|
| src/types/api.ts、schemas.ts | TaskSummary/Page、完整ActionPreview、ApprovalPage及治理响应校验 |
| src/services/approvals.ts | 提案、动作/审批读取、授权分页、决定和撤销 |
| src/services/tasks.ts | 任务列表筛选、治理resume，复用cancel/reconcile与TaskView解析 |
| src/services/action-intent.ts | 主体/项目/源任务作用域内的幂等意图记录 |
| src/features/workspace/proposal-preview.tsx、chat-thread.tsx | 从真实分析结果进入提案、展示完整固定快照和后续入口 |
| src/features/approvals/* | 审批列表、详情、结果和按权限执行的操作 |
| src/features/tasks/* | 筛选、分页列表、任务详情、治理控制与会话跳转 |
| src/components/ui/dialog.tsx、alert-dialog.tsx | 确认、键盘操作和焦点返回 |
| tests/、e2e/governance.spec.ts、tasks.spec.ts、e2e/support/* | 具体状态与并发回归、真实隔离联调 |
| docs/P42_EXECUTION.md、根docs同步入口 | 本批输出、截图、验收与接口问题 |

## 第一批　契约和统一请求

**Interfaces**

- `listTasks(projectId, filters, signal?) -> Promise<TaskPage>`，filters为q/lifecycle/workflow_id/started_from/started_before/limit/offset。
- `listApprovals(projectId, filters, signal?) -> Promise<ApprovalPage>`，filters为execution_state/limit/offset。
- `proposeAction(sourceTaskId, intentKey, {projectId,userId}, signal?) -> Promise<ActionPreview>`，body仅source_task_id，Idempotency-Key独立放header。
- `getAction(actionId, projectId, signal?)`、`getApproval(approvalId, projectId, signal?)`返回ActionPreview，校验项目和对象。
- `decideApproval(approvalId, decision, expectedVersion, projectId, signal?)`、`revokeApproval(approvalId, expectedVersion, projectId, signal?)`返回ActionPreview。
- `resumeGovernedTask(taskId, projectId, signal?) -> Promise<TaskView>`。cancel/reconcile沿用现有envelope/union并补scope校验。

- [x] 增加前端服务/契约回归，覆盖搜索与时间参数序列化、所有任务生命周期及六种guard筛选值、分页响应解析和返回作用域校验。
- [x] 校验完整固定payload、user_id、task/action/approval/operation标识、version/action_version、hash/期限及三个状态维度。未知状态保留显示并禁止推断写能力。
- [x] 移除审批页裸JSON断言和重复私有类型，所有请求带AbortSignal。GET 409提供刷新，写409只重读对象后等待用户决定。
- [x] 运行 `pnpm exec vitest run tests/approvals.test.ts tests/task-queries.test.ts tests/tasks.test.ts`，先观察缺失行为失败，再实施通过。

第一批具体证据与当次门禁见 [P4.2执行记录](../../P42_EXECUTION.md)，接口问题见 [共享同步](../../../../docs/P42_FRONTEND_BATCH1_SYNC.md)。

## 第二批　提案和固定快照

**Interfaces** `ProposalPreview`消费源TaskView及当前身份。`getOrCreateProposalIntent({userId,projectId,sourceTaskId}) -> string`返回本次明确意图的幂等键。

- [x] 在已授权的已完成分析结果处提供提案入口。源码核查显示后端要求repository_mode=github、报告仓库匹配配置、存在合法证据，入口据可验证字段提示条件，提交由后端最终验证。
- [x] 当前提案服务固定采用报告首项issues[0]生成快照，UI按该行为显示入口说明。前端提供完整后端预览供用户检查。
- [x] 本计划采用sessionStorage保存最少的意图UUID、作用域ID和已知action_id，以支持同标签页刷新后的响应丢失恢复。身份失效按现有边界清理。重新登录后先查授权审批记录再允许用户重新发起意图。记录浏览器存储不可用时的明确恢复限制。
- [x] 锁定提交与双击，响应丢失显示“结果待确认”，显式重试沿用同键。新的明确意图须经用户操作产生。成功后显示等待审批及固定预览。
- [x] 完整展示后端返回的repository/title/body/evidence/risk/hash/expires_at/version/action_version及关联ID。大正文使用可滚动全文，确认弹层支持键盘与焦点返回。
- [x] 回归覆盖双击、响应丢失后同键重试、刷新意图恢复、存储不可用、切项目晚到响应和过期预览。
- [x] 运行 `pnpm exec vitest run tests/proposal-preview.test.tsx tests/action-intent.test.ts`，预期具体反例先失败，实施后通过。

本批具体范围、恢复边界和当次门禁见 [第二批执行记录](../../P42_BATCH2_EXECUTION.md)，可选源任务过滤需求见 [共享同步](../../../../docs/P42_FRONTEND_BATCH2_SYNC.md)。

## 第三批　审批和执行结果闭环

**Interfaces** ApprovalCenter统一项目，列表使用真实limit/offset和execution_state。ActionPreview与TaskView分别驱动审批人、申请人的视图。

- [x] 增加审批guard筛选和分页。切筛选回第一页，详情选中以approval_id定位，数据与操作提示绑定主体/项目/对象。
- [x] 决定和撤销使用当前version，自审、过期及已失效状态给明确提示。409刷新列表/详情并要求重新检查快照。
- [x] 申请人任务详情接显式resume/cancel/reconcile。断开普通分析订阅继续复用工作台既有语义。unknown/dispatching仅提供可推断安全操作。
- [x] 审批人核对只接受返回的必要预览。批准后显示ready与approved，申请人显式恢复或独立worker推进，随后查询权威结果。
- [x] 活动详情采用5秒GET刷新间隔，终态、离页和授权拒绝时停止。冲突或权限错误触发对应缓存复核，写请求处理中锁定重复操作。
- [x] 真实Issue链接按https/http协议校验。200 failed显示reason_code，late_cancel展示已有外部结果及取消竞态。
- [x] 运行 `pnpm exec vitest run tests/approval-center.test.tsx tests/task-operations.test.tsx`，覆盖自审/过期/冲突、快速切详情、200 failed、PAUSED业务完成、unknown与late_cancel，具体反例先失败再修正。

本批实现、独立审查及治理浏览器证据见 [第三批记录](../../P42_BATCH3_EXECUTION.md)，共享接口进度见 [第三批同步](../../../../docs/P42_FRONTEND_BATCH3_SYNC.md)。第四批中的治理测试host与5个浏览器场景已提前验证，任务中心相关项目继续按下列未完成项接续。

## 第四批　任务中心和浏览器验收

2026-11-06按用户“推进3，测试无需太多”执行，精简为4项新增关键检查和2个新增浏览器场景，复用既有治理回归。原完整浏览器矩阵按后续产品验收安排，本轮以任务中心及受影响治理路径为验收范围。

- [x] TaskCenter接授权TaskPage，支持q、lifecycle、workflow_id、创建时间和分页。日期按本地时区输入并转换Unix秒，区间为[started_from,started_before)，提交前校验，422保留输入。
- [x] URL保存项目、筛选、offset与选中task。详情读取权威TaskView，按身份与工作流展示治理操作，使用服务器session跳转工作台。
- [x] 空页展示同条件total，提供上一页与返回有效页。GET409最多补读一次并保持条件，持续冲突给手动刷新入口。
- [x] 扩展现有组件检查与日期/URL检查，覆盖组合筛选、无效区间、空页、冲突和翻页拒权清理，复用已有离页中止及治理拒权反例。
- [x] 复用既有governance及合成历史test host，增加两个独立任务用户，沿用真实后端和BFF，真实外部写入为0。
- [x] 新增tasks浏览器场景验证筛选、并列分页、URL刷新/前进后退、服务器会话跳转、两种项目切换和翻页撤权。治理5场景复用第三批。
- [x] 运行任务/治理定向浏览器验收和前端门禁，1440px与390px截图检查。25项历史浏览器矩阵沿用第三批证据，本轮仅重跑受影响路径。
- [x] 一次独立审查，修正清除筛选保留未提交草稿的问题。更新执行记录、实施状态、API与共享同步。

当次结果见 [第四批记录](../../P42_BATCH4_EXECUTION.md)，后端需求统一见 [第四批同步](../../../../docs/P42_FRONTEND_BATCH4_SYNC.md)。

## 完成条件

P4.1历史回归通过，P4.2治理与任务中心的新流程均可经正常UI操作。外部发送次数、授权拒绝和业务结果由隔离后端证据核对。文档分别记录合成源报告、Mock模型、本地MCP/HTTP夹具、真实只读模型和真实外部动作的实际验证范围。

本批交付范围为前端B3及B4任务中心核心能力，后续前端批次按P4阶段计划另行细化。
