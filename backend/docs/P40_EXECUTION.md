# P4.0 历史查询 API 执行与验收

2026-11-05。**P4.0 后端范围完成，P4.1 浏览器联调待执行。P3 冻结验收仍未通过。**

本批交付三个授权只读接口：GET `/devpilot/tasks`、GET `/devpilot/sessions`、GET `/devpilot/sessions/{session_id}`。未修改前端代码、P3 冻结数据或历史报告，未读取开发者 `.env` / 原业务库，付费模型调用和 GitHub 写入均为 0。

## 实现与安全边界

- 新增 `src/devpilot/product_queries.py`：从同主体、授权项目的 `dp_tasks` 及最新 `dp_task_runs` 绑定出发，SQL 过滤、聚合、稳定排序和分页；同一逻辑任务只计一次，使用当前 attempt 的 run/session 标识。
- 新增 `src/devpilot/product_api.py`：显式 DTO、参数范围和三个 GET 路由；`main.py` 最小注册，复用现有 Bearer、Principal 与 Policy。项目必填；查询开始及返回前复核权限。
- `observability.py` 的 `TraceSink.result` 新增可选已验证 native_run，产品查询复用权威 TaskView、治理状态与脱敏。既有调用保留默认路径；精确 run 与当前绑定不符时拒绝投影，产品接口以 409 要求重新读取。
- 摘要取同一授权任务最后一次持久 `plan_selected.summary.plan.reason`，先脱敏、规范空白并裁剪 160 字符，再参与搜索；无可用摘要使用 task_id。会话标题取最早任务摘要，更新时间取创建/持久事件时间最大值，不使用查询时钟。
- user_message 只接受用户/会话/run/workflow 均相符的 `devpilot-analysis` 原生字符串输入，最多 8000 字符并脱敏。结构化输入、发布工作流、无法确认原始输入等返回 null，不拼接系统提示或其他运行输入。
- 现代原生记录使用索引 get_run 读取页内确切运行。旧 session blob 回退按主体/会话限定，每请求缓存一次；不向客户端返回原生 session/messages/context。

完整跨端契约见 [B2 历史 API](../../docs/B2_HISTORY_API_REQUEST.md)。

## 本地验证证据

命令工作目录均为 `backend/`，使用 `uv run --locked`。测试使用隔离临时 SQLite、临时项目与合成身份。

| 验证 | 实际结果与产物 |
|---|---|
| 新接口先失败后实现 | 初始 16 failed、4 passed；初稿 SQL 多余字符造成 12 failed、8 passed，修正后 20 passed；原始日志保留 |
| 独立审查反例 | 原生 workflow 不匹配和重复全会话读取两个反例先失败，修复后产品 API 26 passed；另补旧格式缓存和过期 run 拒绝，相关 2 项通过 |
| 最终受影响回归 | `pytest tests/test_product_api.py tests/test_auth.py tests/test_authorization.py tests/test_api.py tests/test_governance_api.py tests/test_governance_events.py -q`：**71 passed、2 warnings，62.70 秒**；[日志](../../artifacts/p40-final-release.log) |
| 静态检查 | `ruff check src tests` 通过；`ruff format --check src tests`：104 files already formatted；`uv lock --check`：125 packages |
| 真实应用 HTTP | TestClient 调用实际 POST 工作流生成两轮纯偏好任务，再通过三个 GET 读回持久记录；跨用户/跨项目会话 404，无认证 401，空页正确；[响应样例](../../artifacts/p40-api-evidence.json) |
| OpenAPI | 实际应用 OpenAPI 已注册三个 GET；[产品接口 schema 摘录](../../artifacts/p40-openapi.json)，完整服务仍由 `/openapi.json` 提供 |
| 冻结保护 | `python scripts/validate_p3_dataset.py` 返回 valid；308 个 P3 历史产物/保护文件逐文件 hash 未变，见 [保护记录](../../artifacts/p40-preservation.json) |

71 项包括 28 个产品 API 测试实例与 43 个既有认证/查询/治理回归，覆盖双用户双项目、同名客户端会话、无绑定原生会话、并列时间、字面搜索、分页、当前 attempt、撤权、脱敏、输入归属、空值降级和状态一致性。两个 warning 均为既有 Agno OpenAPI `get_config` 重复 operation ID，本批没有修改该上游路由。

首轮最终回归加载的是过期 run 分支修改前的模块，记录为 1 failed / 70 passed，保留 `p40-final-targeted.log`；最后一次在修正后的源码上重新运行得到上表 71 passed，不覆盖早期失败。HTTP 产物首次捕获遇到 Windows SQLite 池文件占用，捕获脚本补显式关闭本进程 SDK 数据库池后成功，原失败日志也保留。

## 审查与取舍

独立只读审查提出两个重要问题，均补受控反例后修复：原始输入必须核对实际 native workflow；页内任务不能重复读取整段原生会话。额外加入绑定变化时拒绝过期 run 的测试。未程序化拼接输入，也未另建状态机。

现代格式避免全 session 读取；旧 blob 兼容仍可能一次读入较大历史，后续可用迁移优化。本批未做万级数据性能/并发压测。SQL count/items 位于同一读取事务，但权威 TaskView 与原生记录通过现有连接读取，未声明跨全部存储的全局快照；绑定变化检测返回 409。跨请求 offset 页在新增数据时可能移动。

Git 无 HEAD，沿用当前目录；初始相关文件快照保存在 `artifacts/p40-before.zip`，未创建隐式提交或推送。

## 未覆盖与下一步

- P4.1 由前端完成真实隔离后端+BFF浏览器的登录→两轮→刷新→列表→详情→继续多轮，以及权限失效、分页和身份切换。未修改前端 B2/F0 完成标记。
- 本轮 HTTP 为进程内真实 ASGI 应用与持久化工作流，不是浏览器、独立端口或 Compose 部署验收。
- 纯偏好任务用于验证持久历史，不提供真实模型语义质量证据。P3 引用/格式问题及冻结未通过结论原样保留。
- 部署、资源管理与治理界面继续按 P4 后续批次推进；不由这三个查询接口代表整项目完成。

下一入口：[P4.1 前端交接](../../docs/P40_FRONTEND_HANDOFF.md)。

临时产物清理记录：首次捕获遗留的隔离合成数据库目录 `C:/Users/31212/AppData/Local/Temp/devpilot-p40-cnimlclg` 在进程结束后尝试清理，自动审批策略以 `blocked by policy` 拒绝，未重试或绕过；目录可能仍保留合成测试数据。最终成功捕获使用的新临时目录已由脚本正常关闭数据库并清理。此项不改变接口验证结论。
