# M2 运行与验证

沿用[M1构建和私有配置](../m1/README.md)。重新构建wheel和jar，运行bootstrap补齐两个方向的服务身份令牌，再构建并启动同一Compose project。RabbitMQ重启时导入新增的取消/结果重试拓扑。

```bash
python3 deploy/m1/bootstrap.py
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 restart rabbitmq
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 up -d --build --wait
```

`agent-worker`默认要求`DEVPILOT_EXECUTOR_MODE=stub`。API和worker使用同一个引擎镜像，工作角色可通过`--role consume/execute/publish/reap`独立运行。默认`all`顺序完成各角色，阻塞替身期间事件发布会延后到执行返回。长任务的独立发布/接管角色部署接续M3。

任务body仍为`project_id/message/session_id`。M2替身支持`[stub:insufficient]`、`[stub:clarify]`、`[stub:fail]`和`[stub:block]`，其余目标返回受控完成结果。报告正文带`executor_mode=stub`。

| API | 用途 |
|---|---|
| `GET /api/v1/tasks/{task_id}` | 当前业务状态、完成语义、报告引用和事件覆盖状态 |
| `GET /api/v1/tasks/{task_id}/report` | 已接收并通过作用域/大小/hash检查的报告 |
| `POST /api/v1/tasks/{task_id}/cancel` | 持久化取消并投递控制命令 |
| `GET /api/v1/tasks/{task_id}/stream` | 持久task_sequence事件与opaque Last-Event-ID |

SSE每批最多20条，单实例最多64条连接，每条连接约25秒后结束，客户端携带最后event_id重连。未知或跨任务游标返回400，连接内每次读取/发送前复核凭据和项目权限。响应带`X-Accel-Buffering: no`，部署代理可使用[配置片段](nginx-sse.conf)。本批直接HTTP验证SSE。

取消先提交时，控制面将迟到的执行成功投影为可见取消事件，保留execution_event原始消息供核对。GET与可见终止事件的完成语义一致。出现sequence缺口时显示`event_coverage=gap`，后台每5秒尝试从受认证引擎历史补取。M2单次执行事件很少，历史API每次最多100条，更长历史的分页追赶接续M3。

## 精简门禁

在虚拟机隔离checkout执行。脚本会启动临时第二个Java实例，停止/重建当前project的worker和控制面，注入实际进程退出，并保留数据卷。

```bash
python3 tests/acceptance/m2_runtime.py --project devpilot-m1-20261116
python3 tests/acceptance/m2_projection_regressions.py devpilot-m1-20261116
```

组合脚本包含11组场景，定向脚本包含2个审查回归。数据库租约过期通过提前调整测试记录时间来缩短等待，进程退出使用实际退出码71–75。Java提交后ACK丢失通过单次测试容器的JVM参数`-Ddevpilot.test.haltAfterProjection=true`注入，常规部署保持默认参数。脚本日志和verification.json保存在私有runtime目录，脱敏汇总提交到验收文档。

已有Bearer连接的SSE通过MySQL持续复核身份和项目权限。新连接仍需通过Java认证入口的Redis探活。超出重试次数的消息进入DLQ，恢复时保留原execution/message/sequence和不可变内容。
