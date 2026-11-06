# DevPilot 前端产品设计

日期：2026-11-04。依据 `DevPilot_Frontend_Codex_Spec.md`、用户提供的八张页面参考图，以及当前 `backend/` 目录中与认证、任务、SSE、记忆和审批有关的有限代码检查。

**状态：后端 P2.0–P2.6 当前约定范围整体验收通过；前端是已初始化的开发基线，F0–F3 尚未验收。** 前端已有 POST SSE、按 ID 查询和 Last-Event-ID 手动补流，但完整生命周期/自动重连/浏览器闭环仍待完成。P2 进度以 [总验收](../../../../backend/docs/P2_ACCEPTANCE.md) 为准，新的实施入口是 [P2 后前端计划](../plans/2026-11-04-frontend-p2-integration.md)。

## 意图与目标

为 DevPilot 提供可独立构建和部署的企业研发协作 Web 前端。优先让用户安全登录、选择授权项目、创建多轮任务会话、实时查看真实执行阶段和来源，并由有权限的另一位用户完成有版本保护的审批。桌面布局适合同时观察会话、运行和轨迹；手机布局以当前主要内容为先，将辅助信息放入抽屉或切换面板。

## 范围

导航包含登录与用户空间、Dashboard、Agent Chat、执行轨迹、Task Center、Approval Center、Memory、MCP、Knowledge 和 Observability。使用后端实际返回的数据；统计无接口或无采集时显示不可用/空状态。已接入 API 的读写操作调用统一 client，经服务端会话代理到后端；缺少数据/API 的页面先展示带原因的未接入状态，不显示可误导的完成操作。

先统一 P2 契约/身份，再完成历史列表与工作台整链（B1/B2），接着完成提案/审批/执行结果闭环（B3）和任务/Dashboard（B4），最后扩展资源、观测与部署（B5–B8）。当前用户/授权项目摘要已由 /devpilot/me 提供；历史/统计/资源产品 API 仍需最小安全适配，不能由浏览器伪造。

非目标：暴露 AgentOS 原生管理界面；让浏览器访问 AgentOS 管理端点；展示隐藏思维链；未经专项验收承诺逐 token、SSE replay、进程恢复或外部 IAM；不改动 Python + Agno + AgentOS 主体工作流来迎合视觉稿。

## 后端边界

- 后端已提供 Bearer 认证和服务端项目角色检查。CLI 可发放高熵本地 token；此前前端开发轮最小增加 `GET /devpilot/me`，返回当前主体和授权项目角色，不返回 credential ID 或令牌。
- 已有任务 POST、单任务 GET、业务 SSE、记忆列表/捕获/修改/删除、动作建议、审批列表/详情/决定/撤销和任务 resume/reconcile/cancel 路由。治理 writer/worker、持久恢复/取消/核对已验收；审批批准不能据此宣称 Issue 已写入，必须查询实际执行结果。
- 初始任务 SSE 通过 POST JSON；由后端发出带 ID 的事件和 `X-Task-ID`，包含 Agent 阶段、工具、上下文、计划/复核摘要。前端已有初次 POST、GET 查询及 GET events 手动补流；自动重连、正常暂停点识别和完整 P2 result 适配待完成。事件补读、继续执行、取消请求和实际副作用结果分开建模，不能相互替代。当前未证明模型逐 token 输出。
- 当前用户/授权项目摘要已由此前最小补充的 `/devpilot/me` 提供。已查看路由尚无任务/会话列表、聚合仪表盘、MCP 管理、知识文件上传/索引、trace 查询等对应产品接口；正式实现前以针对性的当前源码与测试再次确认，避免重复已完成的 P2 能力或与后续 P3 工作冲突。

## 视觉与交互

按参考图的内容分区设计一致的应用 Shell：侧边导航、当前工作区标识和窄顶栏。默认采用克制的深色企业界面，中性黑灰底色、清晰表格和少量青绿色状态色，避免营销式卡片。使用 shadcn/ui 基础控件、Lucide 图标、键盘聚焦、空/错误/加载/无权限状态。

Agent Chat 桌面采用可伸缩的三栏：会话列表约 260px、对话主栏、任务 Inspector 约 320px。Inspector 用 tabs 查看 Agents、Tools、Sources 和 Timeline；只呈现后端公开摘要。消息流渲染安全的受限 Markdown，流式过程中显示真实阶段更新；没有 token delta 时不显示假 typing 或波形。取消按钮只在后端明确支持该类任务时启用；普通分析的中断连接不能叫取消。刷新后通过后端 task/session 数据恢复；没有后端记录时说明不能恢复。

### 八张参考图的采用方式

| 页面参考 | 采用的信息结构 | DevPilot 调整 |
| --- | --- | --- |
| Agent Workspace | 会话、主对话、右侧执行/工具面板 | 以真实角色事件和来源替代波形及假进度；手机采用面板切换 |
| Approval Center | 左待办、右预览、明确决定入口 | 展示目标、固定参数、到期时间、版本及实际执行结果 |
| dashboard | 指标、趋势、近期任务分区 | 指标来自聚合 API；无采集显示缺失，不填 0 或参考数字 |
| Task Center | 队列与详情并列、筛选 | 任务状态由服务端定义，先列表后详情，手机独立详情页 |
| Memory | 类型、时间与内容摘要 | 采用现有 user/project scope；不编造知识图谱和健康评分 |
| MCP | Server 表格、工具详情 | 只显示有真实管理 API 的配置状态和调用数据 |
| Knowledge Base | 文件表格、上传与索引状态 | 支持格式/大小以实际解析链为准，不复制参考图的 PDF/Office 能力 |
| Observability | 时间范围、趋势、Trace 列表 | 只显示已采集指标；Token、耗时和费用分别定义口径 |

默认全站统一深色主题，不把浅色参考图直接混入部分页面。先保证 1440px 桌面、768px 平板和 390px 手机的可用性；320px 宽度无整体横向溢出，长 ID 和代码允许局部滚动。所有弹层有焦点管理和键盘退出；状态除了颜色还显示文本。

Approval Center 延续参考图的双栏列表/详情：左侧显示真实审批状态和筛选，右侧展示固化动作、目标、参数摘要、风险、版本与任务。确认、拒绝、撤销提交 `expected_version`；409 后重新获取对象。移动端切成列表页与详情页。

Task Center 采用可搜索、可分页的紧凑表格与行详情。Memory 采用类型/范围筛选表格与删除确认。Knowledge、MCP、Observability 在真实 API 可用时使用同一数据模式和单位；缺失指标采用空态，不填零值。

## 架构选择

1. Next.js App Router 与服务端同源 BFF：推荐。页面 UI 与后端凭据隔离，由服务端代理携带加密存储于 HttpOnly、SameSite Cookie 的本地访问令牌；后端地址与会话密钥只在 server env。变更请求校验 Origin/同站策略；登录时在服务端验证 token。部署多一层 Node 服务，符合浏览器凭据边界和同源部署约束。
2. Next.js 浏览器直接调后端 Bearer：部署更直接，但访问 token 暴露在浏览器运行时并增加 CORS 与请求伪造管理负担，不采纳。
3. 独立身份服务与完整 OAuth/OIDC：更适合已有企业 IAM 的组织，但当前没有对应身份提供者配置，不能假定可用；可作为后续集成点。

使用 Next.js App Router、React、TypeScript strict、Tailwind CSS、shadcn/ui、TanStack Query、Zustand、Zod、Lucide。服务端 API client 管会话与转发，客户端业务 client 只请求同源 `/api/*`。SSE 使用 fetch + ReadableStream POST parser；event adapter 把后端事件转换为内部 union，按 event ID 去重，流结束后必须 GET 最终状态。AG-UI 目前未注册，不创建未经验证的 AG-UI endpoint。

## 安全和数据策略

访问 token 由管理员通过后端 CLI 发放；产品登录接收 token 并仅在服务端校验及加密封装。浏览器存 HttpOnly cookie，不写 localStorage，不将 token 回传给客户端 JS。生产强制 `AUTH_SECRET`、Secure cookie、SameSite、严格 Origin 校验和服务端 API 路径白名单。生产入口公开 Nginx HTTPS 和前端；后端仅容器网络可达；Cookie/Bearer/API Key 不写日志。

服务端角色检查是授权边界；前端根据 `/me` 提供的 project permission 呈现导航与表单，资源动作仍由后端验证。SQLite/向量数据卷保持持久化；不改写或清理已有用户数据。Compose 部署提供健康检查和备份/恢复操作说明。

## 验收

- 无效令牌被拒绝；未认证请求不能访问业务 API；退出清除 Cookie，生产可撤销会话另行实现与验收；浏览器 JS、source map、构建产物都不含 bearer、AUTH_SECRET 或模型凭据。当前加密 Cookie 不是可撤销服务端 session。
- 工作台提交真实 POST SSE，请求只显示后端传来的 Agent/工具事件，终止后 GET 权威结果；事件重复去重、失败/暂停/断线区别清楚、取消使用真实 endpoint。
- 刷新可读取持久 task/session 结果；前端无后端列表时不宣称列出全部历史。
- 另一授权审批人可作出版本化真实决定，UI 不宣称批准就是 Issue 创建成功。
- Memory 修改/删除在接口返回后刷新确认；Dashboard 与资源管理页无硬编码数据。
- TypeScript、lint、单元/组件、E2E、安全扫描、production build 和 Compose 配置逐项报告实测结果；当前后端不可支持事项单列。

## 实现决定

产品采用用户指定的独立 Next.js + BFF 实现。任务/审批/记忆优先复用现有业务路由；补充当前用户/授权项目与历史列表契约只限有 UI 依赖且用已有安全策略过滤的接口。其他后端扩展以当前项目交付节奏为准，不绕过已有审批边界。现有与拟新增契约分别记录在 [API 对接说明](../../API_INTEGRATION.md)。

## P2 完成后的实施取舍

继续采用现有 Next.js+BFF，不另建认证网关或治理系统。比较“同时展开全部页面”和“先形成可验收核心闭环”后，本计划建议后者：现有前端基础已足够，主要风险是状态解释、权限隔离及副作用恢复；先用 B1–B3 验证这些契约，避免大量页面建立在错误类型上。该顺序由本次规划提出，不将其描述为用户新增决定。

UI 复用八张参考图的布局与原深色主题，不重新做视觉选型。审批人停留在必要动作预览，申请人在任务详情查看完整轨迹/恢复。unknown/dispatching 只开放只读核对，late_cancel 与实际远端成功同时展示。普通分析不冒充治理恢复。

生产身份采用分步门禁：开发批次复用当前 CLI 业务令牌与 Cookie，生产前改为可撤销的不透明 Web session、共享限流和明确可信 Origin；后端逐请求授权继续有效。首版保持单机 SQLite/LanceDB，Compose API/worker 同库，反代只开放 BFF，生产 TLS/备份恢复必须实际验证。没有企业 IAM 或分布式 HA 的完成声明。
