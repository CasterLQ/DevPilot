# DevPilot 跨语言契约

当前固定版本：v1.0。语义入口：[通信契约](../docs/architecture/communication-v1.md)。

2026-11-16 M6兼容扩展：analysis-requested.payload.repository_ref额外允许受信任owner/repo（总长≤128），旧opaque引用/null保持兼容；共享cases增加正/负例，Python105、Java106门禁通过。两端更新后才启用使用该格式的任务触发。配额内部v1见 [quota](quota/README.md)，不新增分析MQ事件类型。

- `v1/*.schema.json`：八份共享Schema；envelope只提供公共定义，消费时必须选择具体根Schema。
- `v1/examples/`：合成消息/HTTP样例；`v1/cases.json`包含两端共用的有效/无效案例及预期错误码。
- `python/devpilot_contracts/`、`java/src/main/java/com/devpilot/contracts/`：可复用校验和请求指纹；不认证用户，不连接数据库/MQ，不接收任意Schema URL。
- `tests/python/`：独立uv测试环境；`tests/java/`：用固定Boot BOM/Jackson3构建校验库与测试，不是控制面服务。

从仓库根执行：

```powershell
uv sync --project contracts/tests/python --locked --python backend/.venv/Scripts/python.exe
uv run --project contracts/tests/python --locked pytest contracts/tests/python -q
mvn -f contracts/tests/java/pom.xml -B -ntp verify
uv run --project contracts/tests/python --locked ruff check --config contracts/tests/python/pyproject.toml contracts/python contracts/tests/python
```

本批不需要虚拟机数据库、模型Key或GitHub凭据。未来服务默认加载打包的Schema，禁止把外部请求参数作为Schema目录或URL。引入字段、时间/字节profile或错误语义变化必须同时更新样例、双端测试与版本策略。
