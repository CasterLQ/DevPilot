# P4 产品化、部署与交付计划

2026-11-05。**P4.0/P4.1工程范围已完成，P4.2后端适配已交付，前端治理与任务中心待接续**。部署目标采用用户选择的单机Docker Compose新环境复现。总体目标沿用 [长期基准](../backend/docs/LONG_TERM_GOALS_AND_ACCEPTANCE.md)，两端细节分别维护在各自docs。

## 入场状态与取舍

- P1/P2已有核心能力及对应范围验收。后端复用Agno/AgentOS、FastAPI、本地令牌/项目角色、SQLite、LanceDB/FastEmbed、既有审批worker/writer。
- 前端沿用Next.js+BFF，B1完成、B2部分完成。工作台、事件重连、单任务刷新、Inspector/Markdown已有证据。完整持久会话历史等待3个查询接口，见[B2请求](B2_HISTORY_API_REQUEST.md)与[B2执行记录](../frontend/docs/B2_EXECUTION.md)。
- P3冻结验收**未通过**。格式自由文本漏检、Planner模板语义分类、真实引用修正和完整语义覆盖继续列为问题，见[P3本地交接](../backend/docs/P33_LOCAL_FIX_HANDOFF.md)。本计划推进产品工程，保留这项质量限制。
- 部署目标为同一宿主机上的独立frontend/backend/worker，统一入口按需要配置Nginx。使用新的空数据目录和可记录的环境进行复现，避免复用开发者用户数据库。容器重启与新环境恢复分别验证。
- 本阶段优先采用项目已有能力构成完整产品原型。公网域名/TLS、企业OIDC、多机HA、PDF/Office深度解析、复杂知识检索和通用Agent中断恢复保留为后续工作，长期目标中继续列出这些差距。

规划时比较了先补产品闭环与先容器化两种顺序。前者直接解除已有B2接口阻塞，再以稳定接口完成容器验收，因此本计划采用先接口/联调、后部署的顺序。技术方向沿用当前实现。

## 分批任务与退出条件

| 批次 | 目标及主要工作 | 退出证据 |
|---|---|---|
| P4.0 历史查询API，已完成 | 后端交付tasks列表、sessions列表、session详情，稳定分页、安全摘要和授权绑定过滤 | 3个接口实际HTTP和71项后端相关回归通过，契约与OpenAPI已同步 |
| P4.1 B2工作台闭环，工程验收完成 | 前端接真实历史接口，串起登录、两轮、刷新、列表、详情、继续多轮 | 前端71项测试、11个隔离后端+BFF Chromium场景通过，Mock和合成夹具范围已记录 |
| P4.2 治理与任务管理，后端适配已交付 | 接续B3及B4核心任务列表，完成提案、完整预览、另一身份决定、申请人恢复/取消/核对 | 同一action/operation的状态一致；拒绝零写入、重复恢复不重复副作用、unknown只读核对、审批人隔离有浏览器证据 |
| P4.3 最小资源管理 | 按三个独立小批次补Memory、MD/TXT Knowledge与受信任MCP只读管理 | 记忆更新/删除与隔离；文档上传→索引→检索→删除的真实状态；工具发现/检查/历史真实可查 |
| P4.4 单机部署与恢复 | 独立镜像、Compose、必要代理、统一健康/就绪状态、数据卷、秘密配置及备份恢复 | 新环境按文档构建启动，重启后状态持久，备份在独立目录恢复并核对任务/记忆/索引/审批账本 |
| P4.5 交付验收 | 三个业务演示、API/架构/启动与故障文档、状态清单、面试材料 | 可复制演示步骤、实际验证报告、完整已知限制，代码/界面/文档相符 |

每批必须能独立运行和验收。P4.3每次只处理一个资源子批次。Dashboard先提供有来源的最小授权任务计数，丰富统计和图表按真实需求追加。P4.0不包含Dashboard或资源上传接口。

P4.4可以在P4.1稳定后提前准备容器结构，最终部署验收应包含已经完成的功能。出现核心身份、数据或治理错误时，先处理该批阻塞。模型语义问题继续记录到P3问题清单。

## P4.0 首批接口与实现边界

请求方为当前认证Bearer主体，所有新接口必填project_id。当前契约来源为[B2_HISTORY_API_REQUEST](B2_HISTORY_API_REQUEST.md)，三个 GET 已实现并在隔离应用 HTTP 验证，见 [P4.0 执行记录](../backend/docs/P40_EXECUTION.md)；浏览器/部署验收分别由后续批次完成。

| 接口 | 输出与排序 |
|---|---|
| GET `/devpilot/tasks` | `{items:TaskSummary[],total,limit,offset}`，started_at DESC、task_id DESC |
| GET `/devpilot/sessions` | `{items:SessionSummary[],total,limit,offset}`，updated_at DESC、session_id DESC |
| GET `/devpilot/sessions/{session_id}` | `{session_id,project_id,items:[{task:TaskView,user_message:string|null}],total,limit,offset}`，任务创建时间ASC、task_id ASC |

- limit默认20、1–100，offset>=0；列表支持可选q，本计划选择q最多200字符，去首尾空白，作为参数绑定的字面文本搜索。任务q仅搜索task_id及脱敏summary，会话q仅搜索session_id及脱敏title。特殊SQL字符按字面处理，过滤与total使用相同条件。
- TaskSummary包含task_id、run_id、session_id、project_id、workflow_id、status、lifecycle、started_at、summary。时间统一Unix秒。SessionSummary包含session_id、project_id、title、updated_at、task_count、last_task_id。updated_at取可访问绑定任务的真实持久更新时间（任务创建/持久事件时间的最大值），不用查询时当前时间；同一时间以task_id确定last_task_id。
- 从dp_tasks及dp_task_runs当前有效绑定出发，先以主体/项目过滤，再聚合、搜索与分页。会话标识应与同一绑定下TaskView.session_id一致，分析和发布工作流按实际会话归属，不合并不同会话。旧无绑定原生运行不进入列表。
- task_count和last_task_id按当前主体可访问的逻辑任务计算，原生attempt不会造成重复任务。详情复用TraceSink.result及既有状态/脱敏契约，不另外解释waiting_approval、unknown或cancel_requested。
- user_message仅在能从确切任务→run→session绑定可靠读出原始用户输入时返回脱敏文本。无法确认时返回null，前端显示不可用。摘要/标题使用相同范围的安全数据，按160字符上限裁剪，无法读取时使用task_id等真实标识，查询过程不调用模型。
- 不存在/未绑定/跨用户/跨项目session统一404，无认证401；已认证但缺tasks.read按既有Policy处理。approver角色不额外获得他人历史。客户端覆盖user_id沿用现有拒绝策略。
- 查询返回显式DTO，不输出原生messages、系统提示、完整context或工具凭据。total和items从同一授权范围读取，稳定排序保证相同数据集下可重复分页；offset分页在跨请求新增数据时可能移动，不宣称快照游标。

## 代码所有权与复用

| 范围 | 维护方 | 建议位置 |
|---|---|---|
| 后端产品查询适配 | 本后端对话 | `backend/src/devpilot/product_queries.py`、`product_api.py`及必要路由注册 |
| 身份、状态与脱敏复用 | 本后端对话 | 现有Policy、TraceSink.lookup/current_run/result和注册项目检查 |
| B2列表/详情及BFF适配 | 前端对话 | 现有`frontend/src/services/history.ts`、工作台、schema及浏览器测试 |
| 共同契约与联调进度 | 两端按自己范围更新 | 根目录docs，本文件与B2请求、同步状态 |
| 部署资产 | P4.4单批明确责任后执行 | `deploy/docker/`、`deploy/nginx/`、根`docker-compose.yml` |

API业务查询与Agent工作流分别维护。product_api/product_queries 已实现产品查询，既有审批/worker/writer继续复用；TraceSink增加可选已验证run投影，避免页内重复全会话加载。

## P4.0 验收清单

- [x] 三个接口正常返回，空列表及空页结构一致，limit/offset/q非法输入明确拒绝。
- [x] 双用户双项目、同名client session、伪造会话、无绑定旧session、并列时间及多attempt场景均只返回可访问记录。
- [x] 任务/会话total、排序分页及last_task_id一致，新增任务与运行恢复后的绑定可读。
- [x] 读取前复核账号、令牌和项目角色；撤权后列表/详情均拒绝。
- [x] 输入、摘要、标题、结果中的秘密按现有脱敏路径验证，响应未含原生context/messages。
- [x] 持久任务处于等待审批、核对中、失败或业务不足时，列表与详情状态一致。
- [x] 更新接口契约/OpenAPI及共享状态，再交前端完成P4.1。

P4.0退出证据包括71项相关回归、Ruff/格式/锁文件、隔离应用两轮持久化与三个GET、308项历史hash核对。P4.1随后已完成浏览器工程验收，见下节。

## P4.1 实际验收

- [x] 正常任务入口生成两轮，刷新从授权会话恢复，再继续第三轮并重新登录读回。
- [x] 列表搜索/分页、详情多页、limit=1、null输入和空搜索状态经实际HTTP与浏览器验证。
- [x] 跨主体/项目拒绝，任务/列表/详情三种读取入口发现撤权后清理和停止受影响状态。
- [x] GET断线补读、主动断流、项目切换和移动端布局有浏览器证据。
- [x] session导航废弃迟到任务回调有受控回归，独立审查的2项Important已修复。
- [x] 71项前端测试、11个Chromium场景、lint/build/typecheck通过并同步文档。

本批工程联调使用Mock模型、实际记忆/检索工作流和有限合成分页记录。当前撤权由客户端请求发现，offset分页遵循后端动态数据语义。P3冻结质量状态为未通过。详细结果和截图见 [P4.1执行记录](../frontend/docs/P41_EXECUTION.md)，下一批按P4.2接续。

## 部署与最终交付边界

Compose验收使用现有本地令牌和单机SQLite，数据库/知识文件/索引/embedding缓存分别明确卷与权限。frontend通过BFF内部地址访问backend，worker使用同一数据库路径和必要凭据。writer沿用已有MCP派生进程设计，先确认与共享目录约束，再决定是否有必要单独容器化。

后端当前main()绑定127.0.0.1，容器入口需显式使用工厂启动并监听0.0.0.0（例如uvicorn devpilot.main:create_app --factory --host 0.0.0.0 --port 7777），宿主暴露范围另由Compose控制。

SSE代理关闭缓冲并验证断开补读，应用就绪须覆盖必要配置与可用数据目录。备份优先使用停止API/worker后的协调快照，覆盖SQLite及知识/索引一致性。恢复后dispatching/unknown仍按原账本只读核对，不能因恢复备份重新派发未知写入。

新环境范围至少包含新容器/空应用数据卷与明确的宿主/CPU/架构信息。embedding首次取得和缓存准备写入部署文档；容器镜像可用不等于依赖已在另一台宿主机实测。最终报告逐项记录实际复现环境。

三个演示沿用长期目标中的仓库分析、跨会话偏好/知识续接、审批与受控Issue动作。工程验收可用明确Mock模型及隔离工具fixture；真实模型/真实GitHub记录单列。真实写入应先形成具体动作预览并完成该动作审批，历史演示Issue授权不扩大到新动作。

P4工程交付状态与P3质量状态分别记录。只要P3冻结验收仍未通过，就保留该限制，项目全目标完成继续待定。

## 测试与上下文预算

每批优先运行与行为有关的定向测试；受影响边界扩大或出现失败时才补全回归。前端typecheck/lint/build按串行运行，避免生成类型竞态。浏览器测试用于跨端闭环，单元与HTTP测试用于接口权限/分页/脱敏，不重复构造镜像测试。

当前只详细规划P4.0，其余批次在前一批退出后再展开。每次结束保存已改文件、实际命令与结果、未完成项、下一入口。下一执行者先读[P4_NEXT_HANDOFF](P4_NEXT_HANDOFF.md)，再按当前批次读取相关代码，避免重新通读P3全部实验。

## P4.2 后端进度追加

后端已增加任务lifecycle/workflow_id/时间筛选，以及审批guard状态筛选和授权后SQL分页。返回前复核权限、可见范围及筛选状态，查询冲突409重读。治理写接口复用P2服务，相关回归121 passed、2个既有warning，静态/格式/锁文件通过。隔离HTTP证据验证幂等提案、另一身份决定、成功一次发送、重复恢复无新增、拒绝零新增。

用户指定后续前端全部由另一对话负责。P4.2完整浏览器闭环由前端按 [共同契约](P42_BACKEND_FRONTEND_CONTRACT.md) 接续，本批frontend/文件未改。后端专项覆盖待办及执行证据见 [P42_EXECUTION](../backend/docs/P42_EXECUTION.md)，P3冻结质量状态为未通过。


## P4.3 Memory后端进度追加（2026-11-06）

按每次一个资源子批次的规划，Memory后端范围已完成。新增key/value搜索、kind筛选和显式分页，未传limit保留旧完整列表。捕获提取后及存储SDK写入紧前复核权限，CRUD、作用域、敏感输入、重建app持久读取与recall均有受控验证。81项相关回归和静态/格式/锁文件检查通过。

前端由独立对话按 [Memory契约](P43_MEMORY_API_CONTRACT.md) 接续。后端下一子批次为MD/TXT Knowledge，再接受信任MCP只读管理。P4.3整体验收待全部资源及浏览器闭环，P3质量状态为未通过。执行与限制见 [后端记录](../backend/docs/P43_MEMORY_EXECUTION.md)。


## P4.3 Knowledge后端完成（2026-11-06）

Memory后的Knowledge后端子批次已完成。UTF-8 MD/TXT安全上传、实际文档元数据、删除、同步项目重建、持久索引job及检索测试已交付，单文件64KiB、当前项目最多200份安全文档。项目共享读取采用knowledge.read/write，操作与RAG通过同一跨进程锁互斥，索引失败/中断可查询，旧实例按代次刷新。

相关回归88 passed、2项symlink权限跳过、1个既有OpenAPI warning。恢复后源码/测试hash一致，4项定向复验及Ruff/格式/锁文件通过，308项P3保护文件核对一致。执行与限制见 [Knowledge记录](../backend/docs/P43_KNOWLEDGE_EXECUTION.md)，前端接 [共同契约](P43_KNOWLEDGE_API_CONTRACT.md)。

下一后端子批次为受信任MCP只读管理，P4.3整体继续等待MCP与资源浏览器验收。P3冻结质量状态为未通过。重名上传409可能使ready变stale的Minor和非跨存储事务边界已记录。


## P4.3 MCP后端及资源适配汇总（2026-11-06）

受信任MCP只读管理后端范围已完成。固定project-readonly服务器支持清单、安全schema实际发现、限时检查和授权任务的终态调用历史。检查结果按用户/项目持久保存，新工作流事件明确记录MCP来源，旧事件以legacy标识表达。viewer/developer读，developer主动检查，配置/凭据和任意工具调用入口由服务端边界控制。

本批83项相关回归通过、2个既有OpenAPI warning，Ruff/114文件格式/锁文件检查通过。真实stdio初始化取消泄漏经独立审查确认，补3个失败反例后修复。实际证据和限制见 [MCP执行记录](../backend/docs/P43_MCP_EXECUTION.md)，前端接 [共同契约](P43_MCP_API_CONTRACT.md)。

Memory、Knowledge及MCP三个后端子批次已交付。P4.3整体等待独立前端对话完成资源页面/BFF及真实隔离浏览器验收。后端可承接具体联调问题并按P4.4细化单机Compose新环境复现。P3冻结质量状态为未通过。
