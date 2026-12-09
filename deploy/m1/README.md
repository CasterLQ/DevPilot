# M1 本地虚拟机部署

运行目录使用独立 checkout。已验证的 Compose project 为 `devpilot-m1-20261116`，虚拟机目录为 `/home/lqtoday/devpilot-m1-20261116`。

2026-11-17 Java业务持久层已迁为MyBatis-Plus3.5.18 Boot4 starter和自定义Mapper/XML，沿用同一Hikari数据源、Spring事务及Flyway V11库；生产代码不再直接使用JdbcTemplate。JDBC驱动和Spring JDBC由starter/Flyway传递引入，仍承担底层连接和事务职责。见[第二阶段迁移记录](../../docs/architecture/execution/MYBATIS_PHASE2_20261117.md)。

## 构建

在仓库根运行。Java使用JDK21，Wrapper固定Maven3.9.16。Python wheel下载目标为Linux x86_64、CPython3.13。

```powershell
devpilot-control-plane/mvnw.cmd -f devpilot-control-plane/pom.xml -DskipTests package
uv build --project devpilot-agent-engine --wheel
uv export --project devpilot-agent-engine --locked --no-emit-project --format requirements-txt --output-file devpilot-agent-engine/dist/requirements.txt
uv run --no-project --with pip python -m pip download --require-hashes -r devpilot-agent-engine/dist/requirements.txt --dest devpilot-agent-engine/dist/wheels --platform manylinux2014_x86_64 --python-version 313 --implementation cp --abi cp313 --only-binary=:all:
Copy-Item devpilot-agent-engine/dist/*.whl devpilot-agent-engine/dist/wheels/
```

将jar、wheel目录、`deploy/docker/`、`deploy/m1/`和`deploy/docker-compose.yml`复制到虚拟机相同目录结构，再执行以下命令。

```bash
python3 deploy/m1/bootstrap.py
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 up -d --build --wait
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 run --rm --no-deps --user 0:0 --entrypoint python \
  -v "$PWD/deploy/m1/runtime/credentials.json:/run/devpilot/credentials.json:ro" \
  agent-engine -m devpilot_engine.provision
```

Bootstrap生成独立数据库、账户、RabbitMQ拓扑及凭据。运行文件位于权限0700的`deploy/m1/runtime/`，凭据文件权限0600。重复运行保留原凭据，数据库初始化脚本仅在空卷执行。更改数据库用户或密码需另行迁移。运行账户无RabbitMQ拓扑修改权限，definitions由bootstrap在broker启动时导入。

MySQL控制库运行账号只有CRUD权限，Flyway使用独立迁移账号。引擎账号限定在引擎库。初始身份为tenant `local`、用户 `operator`、项目 `devpilot`，访问令牌保存在私有credentials文件，数据库仅存SHA256。引擎内部接口使用独立令牌摘要。

## 访问

默认Java与Python只监听虚拟机回环38080/38081。Windows可以使用SSH转发访问。

```powershell
ssh -N -L 38080:127.0.0.1:38080 -L 38081:127.0.0.1:38081 lqtoday@192.168.88.128
```

Java提供`POST /api/v1/tasks`与`GET /api/v1/tasks/{task_id}`。提交时携带`Authorization: Bearer <私有访问令牌>`和`Idempotency-Key`，body包含`project_id`、`message`及可选`session_id`。同键同内容返回同一202快照，改内容返回409。session_id须属于当前租户、用户、项目。

`POST /api/v1/auth/session`可将Bearer身份保存到Redis会话。Cookie默认Secure、HttpOnly、SameSite=Strict。浏览器Cookie写请求通过`GET /api/v1/auth/csrf`取得token，再使用返回的header_name发送。纯HTTP本地浏览器联调需显式设置`DEVPILOT_SECURE_COOKIE=false`。权限和凭据每次读取MySQL复核。

健康入口为Java `/actuator/health/liveness`、`/actuator/health/readiness`及Python `/health/live`、`/health/ready`。引擎 `/internal/v1/identity`要求独立内部令牌。

## 精简集成验证

`compose.integration.yml`临时开放MySQL/Redis/AMQP回环34306/37379/36672。通过SSH隧道连接后，为Java测试进程设置DB、迁移、Redis、RabbitMQ环境变量，另设置`DEVPILOT_TEST_ENGINE_DB_PASSWORD`和`DEVPILOT_TEST_RABBIT_ENGINE_PASSWORD`。执行`mvnw.cmd -f devpilot-control-plane/pom.xml verify`运行8项组合场景。

容器重建验证先使用paused-publisher配置启动，再运行脚本。脚本会停止Redis并重建指定project的容器，保留其卷。

```bash
docker compose -f deploy/docker-compose.yml -f deploy/m1/compose.integration.yml -f deploy/m1/compose.paused-publisher.yml -p devpilot-m1-20261116 up -d --wait
python3 deploy/m1/verify_runtime.py --project devpilot-m1-20261116
```

结果写入私有runtime目录的verification.json。完成后按基础Compose重新启动即可移除测试数据端口。`down`保留数据卷。

M2从现有持久Outbox消费命令，增加Python执行接管、结果回传与Java持久事件/SSE。当前分析命令已可持久投递到队列，引擎骨架提供健康与身份接口。
