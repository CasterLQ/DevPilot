# M4 产品资源运行

延续 [M3运行环境](../m3/README.md)，Compose项目 `devpilot-m1-20261116`，保留现有卷与私有 `deploy/m1/runtime/`。当前镜像为 `devpilot-control-plane:m4`、`devpilot-agent-engine:m4`。Java Flyway V7及Python V4在启动时增量迁移，不删除旧数据。

从项目根目录构建。已有锁定Linux wheelhouse时只更新项目wheel；首次机器按M3构建完整wheelhouse并准备FastEmbed缓存。

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp -DskipTests package
uv build --project devpilot-agent-engine --wheel
Copy-Item devpilot-agent-engine/dist/*.whl devpilot-agent-engine/dist/wheels/ -Force
```

将源码、Compose、jar与wheelhouse同步至隔离VM项目目录后，在该目录执行：

```bash
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 up -d --build --wait
python3 deploy/m4/prepare.py --project devpilot-m1-20261116
```

`prepare.py` 只调整本项目 `/var/lib/devpilot` 隔离资源卷为10001所有者；M3初始化生成root所有权，M4独立构建角色需写权限。当前VM已执行；重复执行不重建索引。新环境先按M1准备凭据/M3初始化，再执行本步骤，不对已有环境重复运行M3初始化。

角色：Java控制面、Python API、consume/execute/publish/reap、resource-worker，加MySQL/Redis/RabbitMQ共10服务。resource-worker负责CPU索引计算，使用可写资源卷和只读模型缓存，2560MiB/2CPU；Python API为1536MiB，执行角色资源限制保持M3设置。数据服务不发布宿主端口，HTTP仅loopback38080/38081。需要浏览器接入时经受控隧道/原有代理指向Java；本批未部署公网入口。

```bash
python3 tests/acceptance/m4_resources.py --project devpilot-m1-20261116
```

这不是健康探针：会创建独立M4夹具、暂停本项目execute/resource-worker、修改夹具blob验证失败后恢复、撤销夹具membership。勿对承载正常任务的环境随意运行。验收结果写入被忽略的 `deploy/m1/runtime/m4-verification.json`。模型/仓库使用明确mock，不读写真实GitHub或新增付费模型调用。

日常资源管理使用 [M4接口](../../docs/architecture/M4_FRONTEND_HANDOFF.md)，无需每次执行初始化CLI。上传/删除/重建必须等待作业终态。失败删除维持blocked，修复后以新Idempotency-Key提交REINDEX恢复；不要手工取消阻塞位绕过删除失效。旧generation暂保留，无自动GC。

交付范围见 [M4验收](../../docs/architecture/execution/M4_ACCEPTANCE.md)。
