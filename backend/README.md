# DevPilot Backend

Python 后端独立工程，沿用 `src/devpilot` 包、Agno + AgentOS 和现有业务模块。
应用配置为本目录 `.env`，相对数据库、知识库及工作区路径以本目录为基准。

```powershell
# 从 DevPilot 根目录进入
cd backend
uv sync --locked
uv run --locked python -m devpilot.main
```

服务监听 `127.0.0.1:7777`，业务接口要求本地 Bearer 令牌及项目角色。
完整配置、CLI 和 API 示例见 [项目 README](../README.md)。

```powershell
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv lock --check
uv run --locked python scripts/accept_p1.py --mode offline --output ../artifacts/layout-p1-offline.json
uv run --locked python scripts/accept_p2122.py --output ../artifacts/layout-p2122-offline.json
```

`tests/` 与 `scripts/` 属于后端，`data/` 保存后端工作区、知识文档和本地运行数据；
后端开发文档位于本目录 `docs/`，验收产物保留在项目根目录 `artifacts/`；
前后端共同维护的契约和联调信息见 [共享文档入口](../docs/README.md)。
`uv run --directory backend ...` 可从项目根目录运行同一命令。

现有模块职责见 [目录迁移说明](docs/BACKEND_LAYOUT_MIGRATION.md)。
当前不将 `devpilot` 改名为 `app`，也不创建只有名称的 agents/teams/workflows 包；
保留 import、CLI、MCP 子进程入口与业务 API 契约。

P2.3/P2.4 增加独立 `devpilot.mcp_writer` 和 `devpilot.governance.worker`。
受控发布任务由 `uv run --locked python -m devpilot.governance.worker --once` 扫描恢复；
持续模式为 `--interval 10`，默认不随 Web 自动启动。写入使用独立 `GITHUB_WRITE_TOKEN`。
运行前确认项目配置的是获准写入的测试仓库。离线验证方式和恢复限制见
[P2.3/P2.4 执行记录](docs/P23_P24_EXECUTION.md)。

P2.5 的持久事件入口为 `GET /devpilot/tasks/{task_id}/events`，通过 `Last-Event-ID`
按当前任务已持久化的事件 ID 恢复；省略该 header 会从第一条事件重放。等待审批、
取消待处理和 reconciliation_required 都不是成功完成。审批预览只返回必要字段，
不会泄露申请人的私有任务事件。验收详见 [P2.5 执行记录](docs/P25_EXECUTION.md)。

P2.6 整体门禁为 `uv run --locked python scripts/accept_p2.py --mode offline --output ../artifacts/p2-offline.json`。
13 场景使用独立 API/worker/MCP/HTTP fixture，不读取真实写令牌。真实模式必须指定私有测试仓库，
先 `--prepare-only` 生成完整预览，经人工批准 action/hash 后再执行。复现命令和证据边界见
[P2 整体验收](docs/P2_ACCEPTANCE.md)；unknown 不允许通过重跑脚本重发 POST。

P3.0 已冻结评估样本和评分口径，命令 `uv run --locked python scripts/validate_p3_dataset.py`
只读校验 `evals/p3_v1/` 的结构、来源、作用域和哈希，不调用模型。36 个 case 尚未做真实
质量评测，`quality_status=not_evaluated`；详见 [P3 评估协议](docs/P3_EVALUATION_PROTOCOL.md)。

P3.1 提供固定评估运行器：`uv run --locked python scripts/evaluate_p3.py run --mode mock_smoke --output ../artifacts/my-p31-smoke`。

P3.2 真实基线及108个运行的人工签注已完成，质量未达到冻结门槛。P3.3 正在修复评分口径、检索与证据审核；当前实现与在线实验进度见 [P33_EXECUTION.md](docs/P33_EXECUTION.md)。测试通过或开发诊断改善不能替代候选的人工语义复核。
输出目录必须新建；逐 case 隔离 SQLite/索引/只读 MCP，保留失败、调用、来源及待填写的人工评分模板。
使用方式、评分 revision 与在线费用约束见 [评估运行与评分](docs/P31_EVALUATION_RUNNER.md)；Mock 不计真实质量成绩。
