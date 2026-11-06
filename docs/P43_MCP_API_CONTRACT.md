# P4.3 受信任MCP只读管理接口与前端交接

2026-11-06前端接入记录追加。四个管理接口已接产品页面/BFF/service/schema，真实stdio发现、检查及工作流调用历史已完成本批隔离浏览器验证。前端实现与限制见 [前端记录](../frontend/docs/P43_MCP_EXECUTION.md)，需后端适配的问题统一写 [前端同步](P43_MCP_FRONTEND_SYNC.md)。下文保留后端交付时的契约与证据范围。

2026-11-06。受信任MCP只读管理后端当前范围已交付，本契约对应P4.3第三个资源后端子批次。前端由独立对话接入MCP页面、BFF及浏览器验收。后台仍使用现有project_mcp及P2独立的写入治理流程。

## 注册与权限

每个授权项目有一个固定server_id，即`project-readonly`。服务端根据ProjectRegistry构造既有stdio服务器，注册概要标明trust=built_in和read_only=true。命令、参数、目录、环境变量和凭据由后端配置，管理响应提供安全字段。

viewer/developer具有mcp.read，可以查看清单、工具发现及本人的授权调用历史。developer还具有mcp.check，可主动执行连通检查。approver沿用审批预览角色。所有请求显式携带当前project_id，Bearer决定主体。

## 四个管理接口

| 接口 | 请求 | 响应 |
|---|---|---|
| GET `/devpilot/mcp/servers` | query必填project_id | `{project_id,servers:[ServerSummary]}` |
| GET `/devpilot/mcp/servers/{server_id}/tools` | query必填project_id，server_id为project-readonly | `{project_id,server_id,tools:[Tool],check:CheckResult}` |
| POST `/devpilot/mcp/servers/{server_id}/check` | JSON仅`{project_id}` | `CheckResult`，状态可能为ok、timeout或unavailable |
| GET `/devpilot/mcp/calls` | 必填project_id，可选server_id、tool、task_id、limit、offset | `{items:[CallEvent],total,limit,offset}` |

ServerSummary包含server_id、name、transport、read_only、trust、repository_configured、last_check。last_check为本人同项目最近一次发现或检查结果，可能为null。清单读取本身不触发连接，前端按checked_at表达检查时间。

GET tools执行真实stdio连接和工具发现，POST check执行同样的协议连接/发现。管理连接传入空远端凭据，不执行发现后的业务工具。ok表示本次连接/发现成功，工具所依赖的文件或GitHub访问能力仍需实际任务验证。

后端对发现过程设置10秒时限，每应用最多2个同时发现连接。超时状态为timeout，error_code=discovery_timeout；其他异常或发现集合不符为unavailable，error_code=discovery_failed。检查记录按用户/项目持久化，应用重建可读回。授权失效时拒绝返回发现结果。

## 工具字段与受信任范围

Tool包含name、description、input_schema、read_only、configured_available。参数schema来自实际发现并经过校验，additionalProperties=false。GitHub工具limit的范围为1–20。

| 工具名 | 能力 |
|---|---|
| list_project_files | 服务端配置目录中的安全文件清单 |
| read_project_file | 安全相对文件读取，沿用64KiB限制 |
| search_project_files | 配置项目内字面关键词搜索 |
| get_project_summary | 当前配置工作区的只读概要 |
| github_recent_commits | 配置GitHub仓库的近期提交读取 |
| github_open_issues | 配置仓库的开放Issue读取，沿用PR过滤 |

发现要求上述固定六工具集合。未配置GitHub仓库时，两个GitHub工具的configured_available=false，其余为true。该字段反映配置是否具备所需入口，前端仍须展示实际任务失败状态。

前端提供清单、发现、检查和历史展示。管理路由未提供任意服务器地址/命令配置或通用工具调用入口，写入能力继续由完整动作审批流程进入。

## 调用历史口径

CallEvent包含event_id、task_id、run_id、project_id、attempt_no、server_id、tool、timestamp、status、duration_ms、attribution。status为succeeded或failed，分别来自持久tool_completed/tool_failed。

limit默认20且范围1–100，offset默认0且非负。tool只接受上述六个只读名称，task_id可选1–128字符，条件按AND组合，服务端过滤授权范围后计数分页。排序为timestamp DESC/event_id DESC。Unix秒用于timestamp和checked_at，duration_ms使用毫秒。

历史仅覆盖本人同项目有效任务/run/attempt绑定的持久终态事件。一次任务可有多个实际工具调用、不同attempt也可各有终态事件。正在执行或只有tool_started的调用暂不计入total，total表示筛选后的终态事件条数。

新工作流MCP调用显式写入transport=mcp与server_id，attribution=recorded_mcp。旧事件只有六工具名称时采用兼容归属，attribution=legacy_tool_name，前端显示来源推断标识。显式标为其他transport/server的事件排除。

公开历史提供安全事件元数据，省略工具参数、结果正文、source_refs和上下文。审批人预览权限也不扩大本人调用历史范围。

## 失败与前端处理

| HTTP或状态 | 前端处理 |
|---|---|
| 401 | 清理失效会话与旧数据，重新登录 |
| 403 / 404 | 当前角色/项目/服务器或资源无权，隐藏受影响内容并停止读取 |
| 422 | 参数不合规或check含额外字段，按实际输入提示 |
| GET tools返回503 | 本次发现失败，重新GET servers读取安全检查状态 |
| POST check返回200且status=timeout/unavailable | 显示检查失败及时间，成功HTTP不代表协议健康 |

前端BFF加入上述精确路径和方法白名单，service/schema解析运行时字段。切身份/项目清理历史和检查缓存，离页中止读取。主动检查按钮按mcp.check对应角色展示，提交期间禁用重复点击。工具发现与检查按显式用户操作触发，避免持续轮询创建子进程。

浏览器验收应覆盖真实隔离stdio发现、检查结果持久化、不同主体/项目隔离、viewer查看与check拒绝、超时/异常、工作流工具事件到历史列表，以及无结果和分页。工具可用性、协议发现健康、任务业务成功分别展示。

## 证据与范围

本批新增及相关既有回归83 passed、2个既有OpenAPI warning，Ruff/114文件格式/锁文件检查通过。初始化取消后的真实连接退出已补反例验证。实际stdio/HTTP响应见 [证据](../artifacts/p43-mcp-api-evidence.json)，后端测试和审查结果见 [执行记录](../backend/docs/P43_MCP_EXECUTION.md)。验证使用临时项目/账号/SQLite与真实本地子进程，工作流模型为Mock。付费模型和真实外部写入为0。

当前注册范围为内置单服务器，管理检查不验证GitHub网络读取和任意工具业务行为。旧事件归属按兼容标识表达，进程中断未落库的调用缺少终态历史。跨请求offset页可能随新增事件移动。前端浏览器、部署与大规模负载证据由对应批次补齐，P3冻结质量状态为未通过。


每应用两个发现连接属于进程内资源上限，多实例总并发、检查记录留存和Semaphore排队/取消压力覆盖待部署阶段按实际环境核查。
