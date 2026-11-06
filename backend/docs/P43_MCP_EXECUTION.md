# P4.3 受信任MCP只读管理执行记录

2026-11-06，受信任MCP只读管理后端当前范围完成。依据 [实施计划](superpowers/plans/2026-11-06-p43-trusted-mcp-management.md) 交付P4.3第三个资源后端子批次。

沿用固定project_mcp服务器，管理提供安全概要、真实工具发现/检查及本人任务的终态调用历史。新代码只接服务端固定配置，前端另对话接续。

当前Git无HEAD，以artifacts/p43-mcp-before.zip和对应hash核对本批变更。P3质量状态为未通过。


## 已实现的行为

mcp_api.py提供四个管理接口，mcp_management.py负责固定注册表、真实发现/检查、用户项目独立的SQLite检查结果及授权终态历史。mcp_client.py共享固定server_id与六工具集合。main.py注册，Policy增加mcp.read/check。workflow.py仅在既有MCP调用的持久trace补transport与server_id来源。

服务器清单读取安全配置概要，不启动子进程。工具GET与check POST实际连接服务端固定stdio，最多10秒、每应用最多两个发现连接；管理连接token为空。发现的六工具集合、参数schema与整个64KiB响应上限均校验，配置不足的GitHub工具明确标记。错误响应仅提供安全状态与错误码。

调用历史按当前用户、项目及准确task/run/session/workflow/attempt绑定SQL过滤计数分页。新显式MCP来源标recorded_mcp，旧只读六工具名称推断来源标legacy_tool_name，其他transport/server及内部/写工具排除。接口不返回工具参数、结果和来源正文。

## 先失败后实现与审查

新增管理测试首先8 failed / 4 passed，4项原有404与非法输入拒绝与新增契约一致，见p43-mcp-red.log。实现后12 passed，见p43-mcp-green.log。第一次产品/MCP/P13/认证授权/API相关回归77 passed、2个既有OpenAPI warning，见p43-mcp-targeted.log。

独立审查确认1项Important，底层stdio已进入而MCPTools.initialize尚未完成时，取消__aenter__不会触发__aexit__，可能遗留连接。新增内存transport的timeout/exception以及真实stdio初始化取消三个反例，先3 failed，见p43-mcp-entry-red.log。project_mcp现在保存MCPTools对象，try中进入并yield，finally在同一任务调用__aexit__，兼容初始化失败的清理。三个反例均通过，见p43-mcp-entry-green.log。真实反例断言Client.is_connected为false，失败分支也显式清理探针连接。

审查的历史多attempt/错误binding和schema畸形/超限覆盖建议已补为三个测试，验证有效attempt均可见、四种错误绑定排除、错误schema与超限发现安全拒绝。Semaphore排队/取消恢复尚缺专门压力测试，作为覆盖边界记录。实际stdio取消与上下文退出已有直接反例。

## 取舍与范围

当前管理固定内置单服务器，未来新增服务器或工具需服务端代码/受信任配置变更。协议发现健康和配置可用不证明GitHub网络读取或任意业务工具成功。检查按用户/项目持久化，未提供项目级共享健康统计。调用历史仅计已持久的完成/失败事件，运行中和崩溃未落库调用未计入终态总数，旧数据使用明确的来源推断标识。

每应用两个发现连接属于进程内资源上限，多实例总并发与检查记录留存策略尚待部署阶段设计。历史SQL复用现有事件索引，未做大规模负载验证。不同请求的offset页可能随新事件移动。

前端浏览器由独立对话依据 [MCP契约](../../docs/P43_MCP_API_CONTRACT.md) 接续。P3冻结质量状态为未通过。清理被拒记录按用户要求保留，由用户后续处理。


## 最终验证和交付

| 验证，在backend目录执行 | 结果 | 证据 |
|---|---|---|
| 管理/MCP/P13/产品查询/认证授权/API相关回归 | 83 passed，2个既有OpenAPI warning，76.51秒 | [最终回归](../../artifacts/p43-mcp-final.log) |
| Ruff | check src tests通过 | [静态记录](../../artifacts/p43-mcp-final-static.log) |
| 格式 | 114个Python文件通过 | 同上 |
| 锁文件 | 125 packages，检查通过 | 同上 |
| 真实stdio及HTTP | 固定六工具发现、检查和重建app读取本人记录 | [实际响应](../../artifacts/p43-mcp-api-evidence.json) |
| 内容保护与交接 | P3保护hash和共同文档链接核对通过 | [当前门禁](../../artifacts/p43-mcp-current-state.json) |

最终相关回归命令如下。

```powershell
uv run --locked pytest tests/test_mcp_management.py tests/test_mcp.py tests/test_p13.py tests/test_product_api.py tests/test_auth.py tests/test_authorization.py tests/test_api.py -q
```

其中18项为本批MCP管理/生命周期/历史与schema测试，65项为相关既有回归。两个warning均为Agno上游get_config重复operation ID。本批使用临时SQLite/项目/合成身份、真实本地stdio；工作流模型为Mock，真实外部写入和付费模型调用均为0。测试证明协议发现和本地只读调用链，GitHub可用性按真实任务状态展示。

用户要求后续前端由独立对话负责，本轮改动集中backend/与共同文档。Git无HEAD，保留文件快照，未创建隐式提交。当前受信任管理采用原固定服务器与现有SDK，成本是扩展服务器/工具集合需经过新的服务端配置或代码审查，异常SDK生命周期由本批回归约束。

Memory、Knowledge和本批MCP三个资源后端子批次已交付，P4.3整体等待前端资源浏览器验收和跨端汇总。单机Compose新环境复现沿用P4.4目标。后端下一步按共享P4入口承接具体联调问题或部署准备，P3冻结质量状态继续为未通过。
