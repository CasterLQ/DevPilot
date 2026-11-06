# P0 验证记录

日期：2026-11-03，Windows / PowerShell / Python 3.13.9。

## 交付边界

- 已实现：安装与锁定依赖、AgentOS Runtime、四个真实 Agno Agent 的 Workflow、真实本地多语言向量检索、独立 MCP Server/Client、SQLite 会话及步骤结果持久化、单元/集成/API 测试、README。
- 离线模式的模型和 GitHub 数据为明确标记的 Mock；在线模式已使用用户配置的真实 DeepSeek Flash API 完成示例研发分析、HTTP/SSE 和持久化联调。GitHub 数据在两种模式下均仍为 Mock。
- P1/P2 未执行，不声明长期偏好记忆、上下文压缩、审批写操作或生产部署完成。

## 实际执行

| 检查 | 命令/行为 | 结果 |
|---|---|---|
| 锁定依赖安装 | uv sync --locked | 通过 |
| 新虚拟环境 | UV_PROJECT_ENVIRONMENT=artifacts/clean-venv 后执行 uv sync --locked | 创建全新环境并安装 124 个包 |
| 新环境 import/config | 新环境运行 scripts/smoke_test.py | 通过，版本与锁文件一致 |
| 新环境 API 测试 | 新环境 pytest tests/test_api.py -q | 2 passed；含真实工作流结果与持久化断言 |
| 完整回归（在线联调修复后） | uv run --locked pytest -q | 15 passed，1 skipped；另有 1 项上游 OpenAPI 警告 |
| 静态检查 | uv run --locked ruff check . | 通过 |
| 格式 | uv run --locked ruff format --check . | 通过 |
| 知识索引 | scripts/ingest_knowledge.py | 5 份文档入库，检索命中真实来源 |
| MCP | scripts/demo.py mcp | 独立进程发现 4 工具，搜索/读取成功，越界读取返回受控错误 |
| 会话 | scripts/demo.py session | 新 SqliteDb 连接读回会话，其他 user_id 读取返回 None |
| HTTP 业务验证 | 独立启动服务后运行 scripts/http_smoke.py | Top 3、文档、四阶段、工具调用、SSE 完成事件和其他用户拒绝访问均满足断言 |
| 真实 DeepSeek API | scripts/demo.py session | 四阶段输出三个问题，真实文档检索与 MCP 调用，SQLite 新连接读取成功 |
| 真实 DeepSeek HTTP/SSE | scripts/http_smoke.py --base-url http://127.0.0.1:17777 --expected-mode deepseek --output artifacts/deepseek-http-demo.json | 普通请求与 SSE 均完成；保存结构化报告和完成事件，其他用户访问被拒绝 |
| 在线结果持久化复查 | scripts/check_live_evidence.py | 新连接读取同会话两次 COMPLETED 运行，其他用户不可读，产物未包含 API Key |

首次向量模型下载已实际完成；新虚拟环境复现使用了本机模型及包下载缓存，未在一台全新的 Windows 机器上测试。

## 回归与审查

- 工具结果适配：Agno 3.1.12 返回 ToolResult，已根据实际结果读取 content。
- 用户隔离：曾复现不同用户使用相同客户端 session_id 时混入会话结果；已在 Workflow 入口做用户命名空间，并测试两个独立持久化会话。
- 流式分发：包装 Workflow.arun 必须保留同步 dispatcher 形式，返回 coroutine 或 async iterator；已修复并增加真实步骤流、复用返回会话 ID 的回归测试。
- 来源：未知来源被拒绝；无知识结果只使用 Mock 仓库来源并注明限制。未做完整语义事实评估。
- 已进行独立只读代码审查，重要问题已修复；没有剩余 Critical/Important finding。

## 已知限制

1. Windows 无创建符号链接权限，symlink 自动化用例跳过；路径 resolve 后检查工作区边界仍有实现，但此环境未执行该条测试。
2. Agno 3.1.12 OpenAPI 存在重复 get_config operation ID 警告；已记录，未修改第三方源码。
3. Minor（暂缓）：MCP 文件枚举先完整遍历排序，再过滤和截取 200 条；大工作区可能较慢，后续可改为剪枝遍历。
4. 本地开发模式没有可信身份认证；user_id 隔离不能替代部署鉴权。
5. 已完成真实 DeepSeek 示例联调；GitHub 仓库仍为 Mock，未进行真实仓库联调、系统性答案质量评估或生产验收。

## 实施决定

- 用户授权直接执行 P0，本次按现有实施说明完成，不再停下来确认非关键架构细节。
- 使用 Agno Workflow 而非 Team，以固定顺序保证核心流程可观察、可测试；P0 不引入动态路由。
- SQLite + LanceDB + 本地 FastEmbed，无额外数据库服务；代价是首次需要下载向量模型。
- 使用 DeepSeek 官方 deepseek-flash 和 Agno DeepSeek 适配器，thinking 关闭；真实联调范围仅限本文记录的示例场景。
- 仅执行 P0，未按整份说明的最终阶段提前生成未经真实模型验收的简历指标。

## 真实联调发现与修复

早期在线尝试中发现并保留了失败日志；最终通过记录不能代表所有历史尝试均成功：

1. Research 多次检索时覆盖旧证据：先用两次互补检索复现，再改为按来源与正文累积去重；新增回归测试。
2. 模型自由文本/多个 JSON 片段造成解析错误：Planner、Research、Reviewer 使用 Agno 的 output_schema 与 JSON 模式，应用端再次按 Pydantic 验证。
3. Agno 默认步骤重试和错误跳过导致失败仍显示 COMPLETED：显式 max_retries=0、HumanReview(on_error=fail)，测试证明错误被持久化为 ERROR 且后续 Agent 不执行。这里仅使用错误策略，不宣称实现人工审批。
4. Developer 偶尔未调用全套必需读取工具：使用 Agno 的命名 tool_choice 强制一次只读收集工具，内部同时执行仓库快照读取与实际 MCP 调用，stop_after_tool_call 防止再次调用。
5. stop_after_tool_call 会将模型前置文字与工具输出拼接：独立审查复现后，Developer 改为从工具回调保存的结构化证据读取，不解析拼接的模型文本；新增说明文字回归用例。
6. 真实流式请求曾触发未知来源拒绝：增加精确 allowed_sources 提示，保留原有严格拒绝行为；没有放宽校验来使演示通过。

最终产物：`artifacts/deepseek-http-demo.json`、`artifacts/deepseek-http-demo.stream.json`；均为实际在线输出，文件不包含密钥并被 .gitignore 排除。真实输出排序为日志 token 泄漏、无限重试、事务未回滚；来源与具体措辞可能随在线模型变化。
