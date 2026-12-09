# 前后端同步文档

- **2026-11-16 M6后端**：[验收](architecture/execution/M6_ACCEPTANCE.md)、[配额/Webhook/诊断契约](architecture/M6_QUOTA_WEBHOOK_API.md)、[部署](../deploy/m6/README.md)、[M7规划](superpowers/plans/2026-11-16-m7-delivery.md)。13组服务门禁通过，公网Webhook与真实writer未启用。

- **2026-11-16 M5后端**：[验收](architecture/execution/M5_ACCEPTANCE.md)、[治理接口与前端交接](architecture/M5_GOVERNANCE_API.md)、[部署](../deploy/m5/README.md)、[M6计划](superpowers/plans/2026-11-16-m6-quota-webhook.md)。20组fixture门禁与7项Java定向测试通过，真实writer未启用。

- **2026-11-16 M4后端**：[验收](architecture/execution/M4_ACCEPTANCE.md)、[前端契约与独立浏览器门禁](architecture/M4_FRONTEND_HANDOFF.md)、[部署](../deploy/m4/README.md)、[M5规划](superpowers/plans/2026-11-16-m5-governance.md)。六组真实服务定向验收通过，前端未改，writer关闭。

- **2026-11-16 M2**：[验收记录](architecture/execution/M2_ACCEPTANCE.md)、[运行与SSE](../deploy/m2/README.md)、[M3实施计划](superpowers/plans/2026-11-16-m3-agent-extraction.md)。

- **2026-11-16 M1契约批次**：[跨语言v1通信契约](architecture/communication-v1.md)、[验收记录](architecture/execution/M1_CONTRACT_ACCEPTANCE.md)、[共享Schema与测试入口](../contracts/README.md)。Task3/4已完成，见[M1验收](architecture/execution/M1_ACCEPTANCE.md)与[虚拟机部署](../deploy/m1/README.md)。

- **2026-11-16 新架构M0完成**：[技术预检记录](architecture/execution/M0_ACCEPTANCE.md)、[运行基线ADR](architecture/adr/0001-runtime-and-storage-baseline.md)、[审查修正](architecture/execution/M0_REVIEW.md)。双平台技术门禁与环境收尾完成。
- **新架构规划**：[Java控制面/Python执行面设计](superpowers/specs/2026-11-16-control-plane-engine-design.md)、[文件迁移映射](architecture/2026-11-16-migration-map.md)、[分阶段路线](superpowers/plans/2026-11-16-control-plane-engine-roadmap.md)。旧版已保存至main与`legacy/python-architecture-20261116`标签；以下记录继续作为旧架构历史证据。

- [工作空间使用指南](USER_GUIDE.md) 与 [产品能力概览](PROJECT_OVERVIEW.md)，面向实际用户的入门资料；[明暗主题与内容更新](../frontend/docs/THEME_CONTENT_EXECUTION.md) 记录本次前端发布。

- [云部署实际验收](CLOUD_DEPLOYMENT_EXECUTION.md)，真实HTTPS/模型/测试仓库与持久化、续期、恢复和受限回退证据；[服务器运维](CLOUD_SERVER_OPERATIONS.md) 含登录令牌读取、启动升级和备份命令。

- [云服务器部署方案](CLOUD_DEPLOYMENT_PLAN.md)，已核实服务器基线、devpilot.lqtoday.top域名、80/443分工、发布/验收/回滚阶段和DNS前置条件。

- [服务器部署教程](../deploy/README.md)，独立镜像/Compose、HTTPS、身份和备份恢复；[本批跨端同步](DEPLOYMENT_FRONTEND_BACKEND_SYNC.md) 明确服务器待验收项。

- [总览与观测 API 契约](INSIGHTS_API_CONTRACT.md)，Dashboard 单快照计数、最新 attempt 跨任务事件汇总、Token 覆盖、独立耗时与 UTC 趋势。前端已接入，见 [补全记录](../frontend/docs/INSIGHTS_COMPLETION_EXECUTION.md) 和 [同步](INSIGHTS_FRONTEND_BACKEND_SYNC.md)。
- [P4.2前端第二批同步](P42_FRONTEND_BATCH2_SYNC.md)，提案/快照联调、恢复边界和可选源任务过滤适配建议。
- [P4.3 MCP前端同步](P43_MCP_FRONTEND_SYNC.md)，页面/BFF/运行时契约和真实stdio联调，后端适配问题统一入口。
- [P4.3 MCP契约](P43_MCP_API_CONTRACT.md)，固定服务器、真实发现/检查与授权历史查询，供独立前端对话接续。
- [P4.3 Knowledge契约](P43_KNOWLEDGE_API_CONTRACT.md)，受控MD/TXT管理、索引作业和检索接口已交付，前端独立对话接续。
- [P4.3 Memory契约](P43_MEMORY_API_CONTRACT.md)，Memory后端子批次已交付，前端独立对话接续资源交互。
- [P4.2后端与前端契约](P42_BACKEND_FRONTEND_CONTRACT.md)，后端适配已交付，前端独立对话接续治理与任务中心。

此目录保存前后端需要共同维护的信息：API 契约变更、联调状态、共同里程碑、部署约定和待协调事项。

- [P4 阶段计划](P4_PHASE_PLAN.md)：产品闭环、单机部署范围、分批验收和取舍。
- [P4 下一批入口](P4_NEXT_HANDOFF.md)：P4.0/P4.1已完成，接续P4.2治理与任务管理。
- [P4.1工程验收](../frontend/docs/P41_EXECUTION.md)，服务器历史、续聊、分页和授权拒绝的实际证据。
- [P4.0 前端交接](P40_FRONTEND_HANDOFF.md)：已实现历史API、实际样例、前端接入与验收步骤。
- [本机前后端完整联调教程](LOCAL_STARTUP.md)，环境配置、角色令牌、工作台与历史、Memory、MCP、Knowledge API、DeepSeek 切换和选做的审批写入。
- [B2 历史 API 契约](B2_HISTORY_API_REQUEST.md)：任务/会话历史查询的已实现契约、权限与文件所有权。

- [前后端同步状态](FRONTEND_BACKEND_SYNC.md)：当前对接基线、联调入口和更新约定。
- [前端下一批交接](FRONTEND_NEXT_HANDOFF.md)：可交给独立前端对话的 B1/B2 任务、接口依赖与验收边界。
- [后端文档](../backend/docs/README.md)：后端长期目标、设计、实施计划、验收与交接。
- [前端文档](../frontend/docs/IMPLEMENTATION_STATUS.md)：前端实施状态、产品设计和对接计划。

后端内部开发记录放在 `backend/docs/`，前端内部开发记录放在 `frontend/docs/`。跨端信息在此归纳并链接到各端维护的详细文档，避免复制多份会失去同步的开发记录。
