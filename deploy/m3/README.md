# M3 执行面运行

沿用 M1 私有 bootstrap 和 Compose 项目 `devpilot-m1-20261116`。凭据只存在被忽略的 `deploy/m1/runtime/`，禁止提交。现有环境已经完成初始化，直接保留其卷与已发布 generation。

从项目根目录构建 Java 包和锁定的 Linux CPython 3.13 wheelhouse，再上传构建产物到虚拟机。

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp -DskipTests package
uv run --project devpilot-agent-engine python deploy/m3/build_wheels.py
```

在虚拟机项目目录执行部署。首次环境先按 [M1 指南](../m1/README.md) 生成私有配置；准备 `deploy/m3/model-cache`，指向已下载的 FastEmbed 模型缓存。执行容器使用只读缓存，模型权重不进入 Git。

```bash
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 up -d --build --wait
python3 deploy/m3/initialize.py --project devpilot-m1-20261116
```

`initialize.py` 构建新知识 generation 并提升 Java 项目配置版本，只在需要发布资源时执行。它不会更新旧 generation。当前以项目概览为初始化文档，模拟仓库配置显式标记为 mock。

默认 `DEVPILOT_EXECUTOR_MODE=agno`、`MODEL_PROVIDER=mock`，通过真实 Agno 图运行离线模型。consume/execute/publish/reap 四个角色分开部署；execute 限制为 2560 MiB 和 2 CPU。数据服务不发布宿主端口，HTTP 只绑定虚拟机 loopback 38080/38081。

实现已按职责拆分到 `storage/`、`runtime/`、`messaging/`。原 `devpilot_engine.execution` 导入与 `python -m devpilot_engine.worker --role ...` 命令保持兼容，Compose 角色参数不变。

已有验收命令如下，会创建隔离任务和故障夹具，不应作为生产健康探针。

```bash
python3 tests/acceptance/m3_runtime.py --project devpilot-m1-20261116
python3 tests/acceptance/m3_capacity.py --project devpilot-m1-20261116
```

`live_check.py` 会产生计费模型请求，需要当次明确授权及私有 `live-model.env`，不是日常验收命令。本批授权已使用一次，不应重跑。报告缺失 usage 保留 null，并附 reported/missing 计数。

完整范围及限制见 [M3 验收](../../docs/architecture/execution/M3_ACCEPTANCE.md)。
