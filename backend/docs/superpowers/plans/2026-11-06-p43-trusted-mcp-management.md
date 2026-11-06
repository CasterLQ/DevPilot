# P4.3 受信任MCP只读管理实施计划

> 采用 superpowers:executing-plans。按任务验证，最终一次独立审查。

2026-11-06。依据共享P4阶段计划，完成Memory和Knowledge之后的第三个资源子批次。当前对话负责后端和共同契约。

## 固定范围与设计

每个授权项目仅暴露当前既有的project-readonly服务器。服务端根据ProjectRegistry构造固定stdio命令，沿用project_mcp生命周期和六个已知只读工具。管理请求只接受project_id和固定server_id。写入MCP沿用P2治理链，与本管理界面独立。

GET servers返回安全注册概要及本人最近检查。GET tools实际连接并发现，POST check只连接/发现，最长10秒，管理连接不传GitHub或模型凭据。工具名称必须在固定allowlist内；参数schema为发现结果，附read_only和configured_available。无配置仓库的GitHub工具标为配置不可用。

viewer/developer具备mcp.read，developer具备mcp.check，approver保持已有审批预览角色。发现前后复核当前身份/项目权限。检查结果按用户/项目持久保存，状态为ok/timeout/unavailable，安全错误码替代异常正文。工具GET连接失败返回503，check返回明确检查状态。

调用历史从本人同项目有效任务绑定的持久tool_completed/tool_failed事件读取，按timestamp DESC/event_id DESC授权SQL分页。新MCP事件明确记录server_id/transport，旧六工具事件可标注legacy_tool_name来源。公开字段仅包含事件/任务/run/attempt、工具、终态、耗时和时间，不输出参数、工具结果、上下文或凭据。历史覆盖口径为持久完成/失败事件，未完成调用不计入终态条数。

## 文件

新增mcp_management.py、mcp_api.py、tests/test_mcp_management.py。main.py注册，auth/policy.py扩展权限，mcp_client.py共享固定服务器ID和六工具名称，workflow.py在既有MCP调用的trace中加明确来源。

## Task 1 发现和检查

- [x] 新增隔离HTTP反例，覆盖固定服务器、真实stdio发现、无任意调用入口、权限和配置/凭据不泄漏。
- [x] 实现服务器/工具列表、限时检查、用户项目独立的持久检查记录、异常安全码。
- [x] 验证超时关闭上下文、异常/未知工具拒绝、等待期间撤权及应用重建后读回。

## Task 2 调用历史

- [x] 新增双用户双项目/并列时间/attempt/只读六工具/隐藏写工具和内部工具的历史测试。
- [x] 在实际MCP trace标记server_id与transport，从当前用户绑定事件授权过滤计数分页。
- [x] 通过真实本地MCP工作流验证事件来源与列表历史，保留旧无来源事件的明确兼容标记。

## Task 3 验证和交接

- [x] 执行新增管理测试和受影响的MCP/工具/任务/认证授权回归，Ruff/格式/锁文件检查。
- [x] 一次独立后端审查，重要问题补反例修复，实际发现的问题按影响处理。
- [x] 保存真实HTTP/stdio证据，更新MCP前端契约、后端记录、共同阶段与长期进度。

本批测试使用隔离数据和真实本地stdio，付费模型与真实外部写入为0。前端独立对话接续资源浏览器验收。P3冻结质量状态为未通过。清理被拒记录由用户后续处理。

## 实际退出（2026-11-06）

当前后端范围完成，18项新增及相关既有回归共83 passed、2个既有warning，Ruff/114文件格式/锁文件检查通过。审查的stdio初始化取消泄漏已补3个RED→GREEN反例修复；多attempt/错误binding及畸形/超限schema专项也已补验证。Semaphore排队/取消压力测试保留覆盖边界，未宣称大规模或跨实例资源验收。实际响应及前端接续见[执行记录](../../P43_MCP_EXECUTION.md)。
