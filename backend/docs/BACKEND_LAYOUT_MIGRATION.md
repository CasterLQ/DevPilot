# DevPilot 后端目录迁移

日期：2026-11-04。本次将既有后端迁入独立 `backend/` 工程，为前后端分离做准备；不改变 P2 范围，不重写后端业务。

## 目录与模块对应

| 迁移前 | 迁移后 | 说明 |
|---|---|---|
| `src/devpilot/` | `backend/src/devpilot/` | 保持包名、import 和模块边界 |
| `tests/`、`scripts/` | `backend/tests/`、`backend/scripts/` | 测试与验收脚本随后端迁移 |
| `pyproject.toml`、`uv.lock`、`.python-version` | `backend/` 下同名文件 | Python 依赖工程独立；锁文件字节不变 |
| `.env`、`.env.example`、`data/` | `backend/` 下同名文件/目录 | 配置及本地数据随迁，原始内容不变 |
| `docs/`、`artifacts/` | 根目录原位置 | 项目文档和历史验收证据继续共享 |
| `frontend/` | 根目录原位置，增加 `public/` | 保留已有前端规划和目录，尚未初始化 Next.js |
| 无 | `deploy/nginx/`、`deploy/docker/` | 部署边界预留，尚无可运行部署配置 |

示意图中的 `backend/app` 不强制替代已有标准 src 布局。对应职责如下：

| 职责 | 当前真实模块（相对 `backend/src/devpilot/`） |
|---|---|
| FastAPI 入口/业务 API | `main.py`、`api.py`、`governance/api.py` |
| Agent 定义 | `agents.py`、`models.py` |
| 多 Agent 协作/工作流 | `workflow.py`、`planning.py`；沿用 Agno Workflow/Parallel，无独立 teams 包 |
| 记忆与历史 | `memory/`、`history.py` |
| 上下文 | `context/` |
| Knowledge/RAG | `knowledge.py` |
| MCP | `mcp_client.py`、`mcp_server.py`、`repository.py` |
| 人工审批/治理 | `governance/` |
| 配置/授权/作用域/观测 | `config.py`、`auth/`、`projects.py`、`scope.py`、`observability.py`、`contracts.py` |

不创建重复转发包，不将 `devpilot` 改名为 `app`；现有 CLI `devpilot`、`devpilot-mcp`、`python -m devpilot.main` 与 MCP 子进程模块名保留。

## 路径与运行约定

从根目录先 `cd backend`，再运行 README 中的 Python/uv 命令；或者在根目录使用 `uv run --locked --directory backend ...`。不再在根目录直接运行 `uv run`。

- `config.ROOT` 为 `backend/`，`PROJECT_ROOT` 为 `DevPilot/`，`ARTIFACTS_DIR` 为根目录 `artifacts/`。
- `.env` 通过绝对定位加载 `backend/.env`；数据库、知识、工作区、向量库的相对路径以 `backend/` 为基准，不依赖启动 cwd。迁移前已核对本地配置使用相对路径，无需改写密钥或路径值。
- 验收脚本默认输出到根目录 `artifacts/`；显式 `--output` 仍相对调用者 cwd。从 backend 运行时使用 `--output ../artifacts/xxx.json`。
- P1/P2.2 新验收清单的源码路径以项目根目录为基准，包含 `backend/` 前缀；P1 门禁继续引用根目录长期基准。子进程 cwd 为 backend，测试/脚本查找保留相对关系。
- 历史计划/验收清单里的 `src/`、`scripts/`、`tests/`、`data/`、`uv.lock` 路径表示当时布局；查找当前文件时添加 `backend/`。历史证据不回写，旧 hash 不代表新布局快照。
- 虚拟环境重新由原 `uv.lock` 创建，未复制旧环境作为可运行环境。旧根 `.venv` 归档到忽略的迁移备份目录，仅用于回退，不应运行其中保留旧路径的启动脚本。

## 验证与保留

源码迁移前备份为 `artifacts/layout-backup/source-before-backend.zip`，不含 `.env`。
`layout-preservation.json` 核对 `.env` 和 data 的 29 个文件字节不变、锁文件不变；37 个后端 Python 源文件中 36 个原样保留，唯一源码调整为 config 的项目/产物路径常量。

最终回归、真实 stdio MCP、localhost HTTP/SSE、P1 离线总验收、审批进程交接、构建及产物 hash 的结果统一见 `artifacts/layout-gates.json`。本次没有付费模型或 GitHub 写入；验收使用临时数据库，用户原库仅随目录移动。

本轮保留 P2.1/P2.2 的已完成范围，下一功能阶段仍为 P2.3；前端 F0–F3 和部署尚未验收。package.json、pnpm-lock.yaml、docker-compose.yml 在对应阶段产生真实可运行实现时再添加。


## 最终验收结果

- `artifacts/layout-tests.log`：**209 passed、1 skipped、1 warning**，216.14 秒；含从根目录、backend 和无关临时目录导入/定位配置的 3 个新进程路径用例。仍保留 Windows 符号链接跳过和上游 OpenAPI operation ID 警告。
- `layout-p1-offline.json`：memory/context/http/feedback 四组件通过，真实 localhost HTTP/SSE、stdio MCP、SQLite 与本地 embedding 执行，模型/仓库为 Mock。
- `layout-p2122-offline.json`：批准/拒绝/撤销三个真实进程退出交接通过，外部写入为零。
- `layout-migration.json`：迁移后的检查脚本可定位原历史备份；仅操作临时副本，两次增量迁移后 16 表/40 行不变，10 会话/15 运行可读。
- 新建 `backend/.venv` 并以原锁文件 `uv sync --locked` 成功；ruff check、格式与 uv lock --check 均通过。
- `uv build` 生成 wheel 与 sdist；仅验证 Python 包构建，不等于 Docker/部署验收。归档中不含 .env、用户数据库或向量库。
- `layout-preservation.json` 与 `layout-long-term-append.json` 记录配置/数据/锁文件保留及长期基准只追加；`layout-gates.json` 核对源码、组件和本批证据 hash。

本批未启动后续功能阶段、未改 API/认证/审批行为、未调用付费模型，也未提交或推送。历史测试/门禁记录继续保留其原快照含义。
