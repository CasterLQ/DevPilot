> 2026-11-05进度更新。P4.1接续已完成，B2/F0工程范围通过71项前端测试、11个隔离后端+BFF浏览器场景及lint/build/typecheck。当前证据见 [P41_EXECUTION](../../P41_EXECUTION.md)，下一批为P4.2/B3。下文保留各批初始计划，真实模型语义质量状态由P3报告管理。

# P2 完成后的前端实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans 在当前会话逐项实施。勾选项表示对应功能/验收在本轮已有实际完成证据；未勾选项仍待实施。用户已授权自主执行；普通实现选择无需重复确认。

**Goal:** 基于已验收 P2 后端，先完成安全登录、持久会话、实时分析和治理审批的 Web 闭环，再交付全部资源页面与独立部署。

**Architecture:** 沿用 Next.js App Router + 同源 BFF + 私有 Python/AgentOS，不重写治理、writer、worker、许可或操作账本。前端统一契约/缓存/事件适配；缺失产品查询只补遵循现有 Policy 的最小业务适配器。

**Tech Stack:** 现有 Next.js、React、TypeScript strict、Tailwind、shadcn/ui、TanStack Query、Zustand、Zod、Vitest、Playwright。锁文件保留；无需求不升级。业务 SSE 是当前协议，AG-UI 不作为前置条件。

**Spec:** [原产品设计](../specs/2026-11-04-frontend-design.md)、工作区根 `DevPilot_Frontend_Codex_Spec.md`；确切现有/拟新增接口见 [API 契约](../../API_INTEGRATION.md)。本计划取代旧 frontend-product 计划的实施顺序，原始 F0–F3 产品范围不缩减。

## 进度基线

- [x] 读取 P2 总验收、P2.6、P2.5 及最新交接；定向核对业务/治理路由、结果模型、权限、事件协议和前端实现。
- [x] 核对 `p26-gates.json` 及两个最终 pytest 日志、双环境矩阵、live 清单；63 个已记录源码 hash、13 个证据 hash 与当前文件一致。
- [x] 更新前端接口/状态/设计/README，并建立本计划。
- [x] 实施 B1。当前 F0–F3 均未验收；本轮只修改前端与同步文档，没有修改后端业务代码或执行远端操作。
- [x] 实施B2/P4.1当前工程范围。
- [ ] 实施B3–B8。

P2 主/独立环境均 273 passed、1 skipped、1 warning 是既有验收结果，本轮没有重跑完整 suite。真实 GitHub 写入验收使用明确的治理源报告夹具，没有本轮真实模型调用。后端 P3 是任务质量评估方向，前端不等待其全部完成才能继续。

## Global Constraints

- 不通读整个后端；每项只检查相关 API、服务签名、表/运行绑定与测试。保留 Python + Agno + AgentOS 架构和用户数据库。
- 所有产品操作接真实业务 API；fixtures 只能用于明确标记的测试，不混入产品运行数据。
- 浏览器不持有模型/AgentOS 管理/MCP 凭据；BFF、Cookie、错误、日志和 bundle 都按秘密边界验收。
- UI 角色限制只辅助交互，后端继续验证主体、归属与项目角色。不能为 approver 开放申请人私有 task/session/trace。
- 普通分析只提供断开订阅；治理 cancel/resume/reconcile 单独受任务类型和权限约束。unknown 不重发。
- B1/B2 完成后先验收 F0；B3/B4 形成核心审批任务闭环；B5/B6 完成 F2，B7/B8 完成 F3 和上线门禁。
- 不创建全仓初始提交。仓库当前 unborn/全量未跟踪，后续按任务核对变更归属，不把后端交付或凭据一起提交。

## Review Focus

1. 会话过期/撤权或切项目时，旧查询、旧流、晚到响应不能展示其他身份/项目数据：B1/B2。
2. 历史 pause、重复/乱序事件、网络 EOF、游标失效不能误报成功或重新 POST 分析：B1/B2。
3. 自审、过期、版本变化和重复决定不能触发副作用；审批人只能见必要预览：B3。
4. dispatching/unknown 与迟到取消不能重新发送写请求；native PAUSED 与业务成功分别显示：B3。
5. 无 usage/指标、无索引状态或部署备份不完整不能被解释为 0、索引成功或可恢复：B5–B8。

## 文件和职责

| 单元 | 负责内容 |
| --- | --- |
| `frontend/src/types/api.ts`、新增 `schemas.ts` | 校验边界、任务/治理/预览/取消响应 union |
| `frontend/src/services/{api-client,identity,tasks,approvals,memories}.ts` | 同源请求、错误、幂等与类型适配；页面不重复实现 client |
| `frontend/src/services/events.ts`、新增 `task-state.ts` | SSE → 领域事件、生命周期/动作能力推导 |
| `frontend/src/hooks/{use-identity,use-task-stream}.ts` | Query 和连接生命周期、恢复/清理 |
| `frontend/src/stores/workspace-store.ts` | 当前项目与面板 UI；不保存 token 或把服务器历史搬入 Zustand |
| `frontend/src/components/ui/*` | 实际 shadcn/ui 控件、焦点/弹层/确认体验 |
| `frontend/src/features/*` | 按页面业务拆分列表、详情、表单、Inspector，重用服务层 |
| `backend/src/devpilot/product_api.py`、`product_queries.py`（新增） | 产品只读任务/会话/统计适配；复用 TraceSink、Agno SqliteDb 与 Policy |
| `backend/src/devpilot/resource_api.py`、`resource_service.py`（新增） | 受控 MCP/Knowledge 接口；禁止任意执行配置 |
| `frontend/tests/`、`frontend/e2e/`、`backend/tests/test_product_api.py` 等 | 组件/网络/权限和真实隔离后端 E2E |
| `frontend/Dockerfile`、`backend/Dockerfile`、`docker-compose.yml`、`deploy/nginx/devpilot.conf` | 独立服务/worker/数据卷、反代和启动验收 |

上述新增路径是实施决定，当前不表示文件已存在；若对应后端已经出现等价安全接口，复用并记录差异，不重复创建。

### B1：先修正 P2 契约、身份与共享状态

**Files:** types/schemas、统一 api-client、task-state、identity hook、workspace-store、session/BFF 路由、AppShell；`frontend/tests/{task-state,proxy-routes,identity}.test.*`。

**Interfaces:** `TaskView` 保留 API 契约全部生命周期字段；`ActionPreview` 与私有任务分型；`CancelResponse={cancel_result,task:TaskView}`；`reconcileTask` 返回申请人任务或审批预览的 union。`getTaskPresentation(view,identity)` 只提供安全 UI 状态，实际写操作仍由服务端决定。

- [x] 先写失败测试：waiting_approval/unknown/cancel_requested 不成功、late_cancel 可与成功并存、native PAUSED 不覆盖账本成功；取消 envelope 和审批核对响应能正确解析。
- [x] 统一 schema、请求 client 和事件字段（sequence/attempt/usage/source_refs/actor/result）。按 Unix 秒转换 GET 与 SSE，移除 TaskCenter 的裸 JSON 类型断言。未知字段/状态安全降级。
- [x] 实现真实用户/授权项目 Shell、退出、无角色入口、统一 401 处理。Zustand 仅管理项目/面板；切项目中止相关流/查询，登出清空 Query 缓存，所有业务 queryKey 含身份/项目。
- [x] 为 BFF 添加明确 Origin 配置、请求体限制、JSON 内容校验、安全错误映射、请求超时与 SSE 例外；转发 X-Task-ID/Last-Event-ID/Retry-After，Location 仅转换为同源路径。敏感写请求不自动 retry。
- [x] 增加路由级测试证明无 Cookie/伪造 Origin/上游异常时拒绝且不泄漏 token/堆栈；401/403/404/409 映射有覆盖。`pnpm test` 8 files / 30 passed，`pnpm typecheck`、`pnpm lint`、`pnpm build` 均通过。

**Exit:** 登录与项目切换不串数据，正确表达 P2 状态，BFF 的失败路径有实际测试。生产可撤销会话/共享限流见 B8，未完成前不宣称上线安全通过。

### B2：完成 F0 工作台与持久会话历史

2026-11-05：既有 API 可支持部分已实现并经63项前端测试、6个真实隔离后端+BFF浏览器场景验证；完整历史/API与真实在线模型验收仍待接续，B2/F0 不标记完成。依据最新共享交接，本批不修改后端源码，历史接口由后端接续，契约见 `docs/B2_HISTORY_API_REQUEST.md`；实施决定与证据见 [B2执行记录](../../B2_EXECUTION.md)。

**Files:** workspace 拆为 `workspace-view.tsx`、`session-list.tsx`、`chat-thread.tsx`、`task-inspector.tsx`、`task-composer.tsx`；stream hook；product_api/product_queries；`test_product_api.py`、`playwright.config.ts`、`e2e/workspace.spec.ts`、隔离启动脚本。

**Interfaces:** 拟新增 GET tasks/sessions/session detail，统一 `{items,total,limit,offset}`（20/最大100）；当前身份+项目过滤，稳定时间/ID 排序。会话详情只返回授权绑定 runs 和安全消息/结果，绝不透传完整原生 messages/context。响应详情在历史恢复与工作台共享。

- [x] 写失败后端测试：双用户/双项目、伪造 session、同名会话、旧无绑定会话、分页与并列时间排序。定向查看当前 Agno SqliteDb 签名与任务绑定，实现最小查询适配器；新接口注册不改变原生管理路由隔离。
- [x] 写组件/服务测试：重复/乱序/切帧/未知事件、历史 pause 后仍有新事件、EOF 但状态运行中、400 游标、401 撤权、用户主动断流、离页清理；不得再次 POST 新任务。
- [x] 实现三栏工作台及 Agents/Tools/Sources/Context/Trace 面板。渲染真实计划、来源、工具脱敏摘要、actor/attempt 和结果；Markdown 禁用 raw HTML，校验链接协议，支持代码复制与安全导出。
- [x] 实现历史搜索/分页、读取会话详情、继续多轮、刷新/重新登录后恢复。活动任务由 URL 中 task/project 标识定位，不能仅靠 React 内存或 localStorage 历史。
- [x] 实现 GET events 自动重连：正常暂停/待核对不快速重试；网络失败 1/2/4/8/16 秒退避最多5次；用户中断不自动恢复。EOF 后 GET 权威视图；权限错误停止，断流保留任务 ID。
- [x] Playwright 启动真实 localhost 后端+BFF，用临时 SQLite/项目和明确 Mock 模型完成登录→两轮任务→刷新→历史→轨迹；模拟断网/恢复、撤权和双用户拒绝。验收采用Mock和隔离夹具。真实模型只读场景与语义质量核验单独待办。
- [x] 跑新增后端测试、`pnpm test`、`pnpm test:e2e -- workspace.spec.ts`、lint/typecheck/build；更新截图和状态记录。

**Exit:** P4.1/F0工程整链验收已通过。实际任务与轨迹来自隔离真实后端，历史与断线恢复已验证。真实模型只读联调另行待办。

### B3：完成治理提案、审批与执行结果闭环（F1 核心）

**Files:** `services/approvals.ts`、`features/approvals/{approval-center,approval-list,approval-detail,action-result}.tsx`、新增 workspace `proposal-preview.tsx`、task operations；`e2e/governance.spec.ts`。

**Interfaces:** 从已授权分析 `source_task_id` POST actions，只为一次显式创建意图生成/复用同一 Idempotency-Key；decision/revoke 使用最新 version。申请人可 resume/cancel；有权限的审批人 reconcile 只解析必要预览，绝不调用他人 GET task/events。

- [ ] 失败测试覆盖：自审禁用且后端拒绝、过期/撤销、409 刷新、双击/响应丢失、列表切换晚到详情、申请人与审批人不同返回、两项目预览隔离。
- [ ] 分析结果提供“创建 Issue 提案”入口，显示后端固化标题/全文/目标仓库/hash 和有效期，不在前端编辑已固化快照；提案成功进入等待审批，不显示发布成功。
- [ ] 审批中心统一项目、分页、真实状态；批准/拒绝/撤销提交期间锁定操作，409 后刷新详情/列表，不静默重新批准。请求成功后显示真实审批状态与执行状态。
- [ ] 申请人任务详情提供“恢复执行”与治理取消；核对提供可选 issue_number。unknown/dispatching 只显示只读核对，绝不重置 operation 或创建新动作作重试；Late cancel 展示已有 Issue。
- [ ] 批准后不默认由审批浏览器调用申请人的 resume。worker 或申请人显式恢复负责推进；UI 查询实际执行结果并展示 Issue 链接，审批界面只读预览轮询在离页停止。
- [ ] 使用真实临时 API/worker/MCP/HTTP fixture 跑批准执行一次、拒绝零写入、重启/重复请求不新增、unknown后核对、迟到取消，记录这是隔离 fixture。引用 P2 既有真实 GitHub 证据；新的浏览器真实写入只在明确预览/授权后单独验证，本轮不执行。
- [ ] 跑 governance E2E、组件测试与定向后端审批/事件/恢复回归；保存完整交互截图及安全断言。

**Exit:** 从分析到提案、另一身份审批、外部结果/失败可完整操作；不扩大审批人读取权限，不重复副作用。

### B4：任务中心和 Dashboard

**Files:** task 列表/过滤/详情组件、dashboard feature、product_queries 聚合、`test_product_api.py`、`e2e/tasks.spec.ts`。

**Interfaces:** 复用 B2 GET tasks；拟新增 GET dashboard，明确 UTC 查询起止范围、更新时间、指标口径和采集覆盖率。本人任务与必要审批预览分别授权聚合，不跨角色开放底层私有记录。

- [ ] 写隔离/筛选测试：状态/类型/时间范围/分页、空集、无 usage、治理已完成但 native PAUSED、过期项目角色及并行 Agent 耗时。
- [ ] 实现实际任务列表、查询/分页、详情/轨迹与能力匹配的操作，普通分析不提供假取消；安全重试只限读取，写操作不自动重新执行。
- [ ] 实现真实任务计数、待审批数和最近运行。无采集显示未采集；Token 仅汇总有 provider usage 的调用，显示覆盖率；不展示虚构费用/模型连通状态。
- [ ] 浏览器验证任务→详情→原会话、项目切换、时间筛选；运行对应前后端测试。

**Exit:** F1 任务/审批真实联动，Dashboard 数字可追溯到同范围的授权记录。

### B5：Memory 与 Knowledge（F2 的文档/记忆部分）

**Files:** memories service、memory feature；resource_api/resource_service 的文档单元；knowledge upload/list/search feature；`test_knowledge_api.py`、memory/knowledge E2E。

**Interfaces:** Memory 复用现有 CRUD/capture，编辑≤2000字符；Knowledge 按 API 契约新增安全适配，初期仅 MD/TXT≤64KiB。拟新增元数据/索引作业持久表，复用现有导入/检索，不把文件上传成功视作索引完成。

- [ ] 失败测试覆盖记忆跨用户/项目、捕获非法/敏感输入、更新/删除后刷新；文件遍历/同名冲突/类型/大小、无权限、部分索引失败、重启后状态和删除后检索不可见。
- [ ] Memory 实现统一项目、捕获、编辑、删除确认及搜索/范围筛选，来源/时间/版本真实显示，不把敏感推断当事实。
- [ ] 定向核查索引/Knowledge 服务签名，增加项目受控文件 ID、持久索引状态/错误码和单项目索引互斥。仅实现已有解析链的真实能力，沿用 Agno Knowledge/LanceDB。
- [ ] 实现上传/进度、文件列表、索引中/成功/失败、删除/重建、真实检索测试及引用。上传/索引/查询分别呈现，不假设即时完成。
- [ ] 临时项目中完成上传→索引→检索→删除→再检索、跨项目同名文件隔离；跑组件、后端和浏览器 E2E。

**Exit:** 文档与记忆管理真实持久化、失败可恢复、资源隔离通过。PDF/Office 属后续解析能力，不混入本批完成声明。

### B6：MCP 工具管理（F2 的工具部分）

**Files:** resource_api/resource_service 的 MCP 单元、`features/mcp/*`、mcp service、`test_mcp_api.py`、MCP E2E。

**Interfaces:** 受信任 Server ID 的只读清单/发现/检查和授权调用历史；Schema 来自真实发现。若增加启停，新增持久 enabled 控制且实际执行链使用它，UI 不做本地开关。

- [ ] 失败测试覆盖非授权角色、任意 URL/命令/环境注入、发现超时、Schema 不兼容、脱敏和他人调用记录隔离。
- [ ] 定向核查已配置只读 MCP 与独立 writer 的注册方式，按固定 ID 返回安全元数据；只读发现和连接检查使用超时/并发限制，不接受用户任意服务器位置。
- [ ] 实现 Server/工具 Schema、真实检查状态和调用历史；凭据只显示是否配置，不返回值。writer 与只读工具的风险/权限区别明确，不能绕过治理调用写工具。
- [ ] 若当前无可靠动态启停服务，本批先明确只读配置；上线资源管理验收需列明支持操作，不能把不可用开关当完成。编辑接入凭据若要开放须另做服务端安全配置契约。
- [ ] 对真实隔离 stdio MCP 验证发现、检查、失败与历史；执行前后端测试。

**Exit:** MCP 页面显示真实可管理范围，无任意命令执行面；F2 对已声明操作完成验收。

### B7：Observability、响应式与可访问性（F3）

**Files:** observability product queries/API、`features/observability/*`、styles/ui、`e2e/responsive.spec.ts`、观测 API 测试。

**Interfaces:** 时间范围明确的安全指标/Trace；复用现有持久事件、usage/source_refs/attempt/actor。只给已绑定当前用户/项目的数据，不透传原始上下文。

- [ ] 失败测试覆盖无采集值 null、时间边界/空集、并行耗时、role Agent 次数与供应商调用不同、跨用户 trace 拒绝、秘密脱敏。
- [ ] 实现趋势、工具成功/失败与采集覆盖率、角色耗时、检索来源和 trace 详情；使用真实数据的图表依赖按需引入，不计算未经证实的成本。
- [ ] 依据八张参考图统一工作台/审批/资源页面，接入实际 shadcn/ui Dialog/Sheet/Tabs/Select，移除 Shell 无效搜索/假待办点等未实现入口。
- [ ] Playwright 检查 1440/768/390，320 无整体横向溢出；工作台面板切换、审批键盘操作/焦点返回、加载/空/错误/无权限状态及 Markdown XSS。
- [ ] 跑观测 API、组件和响应式 E2E，保存四类核心页面截图。

**Exit:** F3 页面指标真实可解释，桌面/移动端核心流程可用。

### B8：生产身份门禁、独立部署与总验收

**Files:** BFF session store、限流、CSP/headers、配置/测试；frontend/backend Dockerfile、Compose、Nginx、`deploy/README.md`、环境模板与备份脚本。

**Interfaces:** BFF 生产会话改为不透明随机 ID + 服务端持久记录（token 加密、8h 到期），退出撤销该 Web session，后端逐请求继续验证原 token；不代表撤销用户所有 CLI token。服务端会话和限流需多前端实例一致，首版可独立 SQLite 卷+单前端实例，明确无 HA；若要多实例先更换共享存储。

- [ ] 先写会话撤销/过期/轮换、错误无秘密、跨站请求、登录/敏感操作限流与多进程一致性测试。登录拟设每来源/15分钟≤10次、敏感写每主体/分钟≤30次；受信任代理剥除外来 forwarded 头，拒绝客户端伪造来源。最终数值配置化并在部署文档注明。
- [ ] 建立独立镜像；Nginx `/api` 只到 Next BFF，后端/API/worker/数据库不开放公网。SQLite/LanceDB/知识文件/会话各卷持久化，API 与 worker 同库共享；只运行已明确配置的治理 worker，不自动使用验收 PAT 例外。
- [ ] 配置 HTTPS、可信 APP_ORIGIN、Secure Cookie、CSP、SSE 不缓冲/长读超时、请求体与文档上限、健康/就绪检查。代理公开端仅 Nginx，模型/MCP/writer secret 仅后端注入。
- [ ] Compose 单机启动、登录/读任务/SSE/审批场景 smoke；worker 未启用时明确不宣称审批自动执行。开发离线模型配置明确标为演示，生产缺密钥不静默切 Mock。
- [ ] 完成一致性备份/恢复演练：停止写入或 SQLite online backup，协调 LanceDB/知识/会话卷与版本，恢复后核验任务/记忆/索引和 operation 幂等绑定。不得只复制活动 .db 就宣称可恢复。
- [ ] 总门禁：frontend typecheck/lint/unit/E2E/build、backend 完整 suite/ruff/lock、依赖安全扫描、前端 bundle 秘密扫描、`docker compose config`、镜像构建与启动/重启/升级 smoke。每项记录实测结果，不能只生成配置。
- [ ] 更新 README、API/部署/状态和功能截图；区分工程 fixture、真实模型只读、真实外部写入、单机部署与正式上线。未获得真实写入动作授权时不追加远端操作，记录验收待项。

**Exit:** 所有必需产品流程及生产身份/隔离门禁通过，独立构建部署和备份恢复有实际证据，才能把“完整 Web 产品”标为交付。

## 实施顺序与首次验收范围

`B1 → B2 → B3 → B4 → B5 → B6 → B7 → B8`。每批先相关失败测试、最小实现、定向验证，再扩大全量门禁；不为纯样式细节新增镜像实现的测试。每批完成更新 [实施状态](../../IMPLEMENTATION_STATUS.md)。

**B1及B2/P4.1已通过当前工程门禁，下一步接续P4.2/B3治理与任务管理。** 首次完整体验检查点是 B2/F0；B3 是第二个重点检查点，覆盖最重要的审批副作用闭环。B5/B6 的缺失 API 是产品适配工作，不能把 P2 完成理解为它们已经存在。
