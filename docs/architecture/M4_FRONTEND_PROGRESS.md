# M4 前端接入进度

更新于 2026-11-16。第一至第四批已完成身份/BFF/权限、任务/SSE/报告/会话、Knowledge/Memory/MCP、基础 insights、M5 治理账本和 M6 配额/诊断的 Java 接入。

前端统一请求 Java `/api/v1`，会话由 Java Redis 管理，BFF 转发 Cookie 和 CSRF。当前开放工作台、任务中心、审批中心、知识库、记忆、MCP、Dashboard、基础可观测性、Token 配额和管理员诊断。

## 第四批结果

审批中心和工作台提案入口已接 M5 原生动作账本；支持动作/待审分页、固定快照、审批版本与内容 hash 决定/撤销、申请人继续/取消、UNKNOWN/DISPATCHING 只读核对及审计。Token 配额页读取租户/项目日桶与预留状态。ADMIN 诊断展示任务生命周期、控制 Outbox、Webhook 接收状态、配额、DLQ 覆盖和引擎状态。Webhook 开关和密钥是服务器配置，不显示为可编辑或已启用状态。

定向合同测试、identity 测试、lint、typecheck 和生产 build 通过。未做第四批 VM 浏览器联调或生产服务验证，详见[执行记录](../../frontend/docs/M4_BATCH4_EXECUTION.md)。后端同步项见[共享同步文档](M4_FRONTEND_BACKEND_SYNC.md)。

## 第三批结果

Knowledge 采用真实 202 发布作业，展示版本、活动/失败/阻塞状态，支持上传、预览、检索、删除和显式重建。Memory 使用显式事实、expected_version 与冲突确认。MCP 使用原生发现/检查和终态调用分页。基础统计保留 null 与 0、业务完成与执行状态的区别。

虚拟机浏览器通过真实上传/重建/检索/删除、Memory CRUD 与并发 409、跨项目偏好和事实隔离、MCP 发现/检查/任务筛选、READER 拒绝及 390px 布局检查。环境模型为 mock。47 项定向检查及 typecheck/lint/build 通过，生产进程启动的附加验证被自动审批策略阻止，留待部署环境验证。

临时测试文档与记忆已删除，独立测试项目和 READER 已停用。详见 [第三批记录](../../frontend/docs/M4_BATCH3_EXECUTION.md)。登出后偶发携带凭据错误提示的客户端竞态已记录待修复。

## 前两批

身份、CSRF、角色/capabilities 和任务提交、SSE 补读、报告、会话与取消已通过虚拟机工程流程，19 项第二批检查通过。共保留 4 个逻辑 mock 测试任务，见 [第一批记录](../../frontend/docs/M4_BATCH1_EXECUTION.md) 与 [第二批记录](../../frontend/docs/M4_BATCH2_EXECUTION.md)。

## 后端协作

当前没有新增必需 API。第四批按已有 M5 治理和 M6 配额、Webhook、诊断契约继续接入，前端操作服从实际角色与 capability。Java 新架构公网发布按 M7 验收。

文档关键词、Memory 组合过滤、MCP 工具/时间过滤，以及旧版任务关键词/工作流/时间查询、友好会话标题，可在后续对应服务端字段交付后恢复。当前界面使用已支持的分页和筛选，这些扩展不阻塞当前资源和任务闭环。
