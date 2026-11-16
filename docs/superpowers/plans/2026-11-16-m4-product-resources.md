# M4 产品与资源适配计划

前置为 [M3 验收](../../architecture/execution/M3_ACCEPTANCE.md)。本文件是下一批计划，本轮不启动 M4。前端改造继续由独立对话负责，本对话提供后端接口和交接。

## 第一批 Java 资源权威

- 定向阅读旧 `backend/src/devpilot/{knowledge_api,knowledge_resources,memory_api,mcp_api,mcp_management}.py` 与已有共同契约。
- 在 `devpilot-control-plane/.../resource/` 增加 KnowledgeController、IndexJobService、MemoryController、McpController。Java 管理作用域、资源元数据、配置版本与发布权限，引擎实现受控计算和持久资源访问。
- 使用独立 MySQL migration、资源作业 Outbox 与版本化 JSON 契约。请求不能注入模型凭据、宿主路径或任意 MCP 地址。
- 首批只打通资源清单、详情、明确的不可用状态与任务/会话查询；输出后端契约与前端页面能力清单。

## 第二批 不可变资源发布

- 在引擎 `runtime/resources.py` 和受服务认证的内部 API 上封装上传、构建、检查、发布与删除失效操作，替代当前操作员初始化 CLI 的产品入口。
- 构建成功并验证 hash 后发布新 generation；失败保留旧可用版本，不发布半成品。删除提交后阻止后续模型/工具边界使用旧文档。
- 记忆查询、修改、删除保持 tenant/user/project 绑定，快照指纹失效；MCP 只开放既有受信任只读工具集合。

## 最小门禁

- 真实 MySQL/RabbitMQ/HTTP 定向验证同名跨租户隔离、撤权、重复资源作业、构建失败保留旧版本、文档删除后旧执行拒绝。
- 前端独立会话验收项目切换/退出清理、跨实例 SSE 补读、任务与报告真实 API、一项资源完整生命周期。不得用静态内容标记能力完成。
- 不新增计费模型调用作为默认门禁；需要真实调用另行确认预算。M5 前不开启 GitHub writer。
- 更新 M4_ACCEPTANCE、机器证据与前端交接，验收后细化 M5 治理迁移。
