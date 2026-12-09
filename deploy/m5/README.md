# M5 Java 治理运行

延续 [M4环境](../m4/README.md)。Compose中Java镜像升级为 `devpilot-control-plane:m5`，Python仍使用已验收的 `devpilot-agent-engine:m4`；本批没有Python执行面改动。Flyway增量迁移V8/V9保存动作、审批、许可账本和安全审计，保留现有卷。

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp "-Dtest=GovernanceSnapshotTest,GitHubIssueWriterTest" package
```

将jar、Compose、部署/验收脚本同步到既有VM隔离项目目录，在该目录执行：

```bash
docker compose -f deploy/docker-compose.yml -p devpilot-m1-20261116 up -d --build --wait control-plane
```

默认API可生成/查看受控提案，writer关闭，任何许可都不能因服务启动而自动消费。没有真实写凭据进入Python。主环境仍只有38080/38081绑定loopback，数据服务不对宿主发布端口。

## 隔离验收

```bash
python3 deploy/m5/fixture.py --project devpilot-m1-20261116
# 等待两个Java就绪后执行；所有报告/身份均使用本次独立m5-*租户
python3 tests/acceptance/m5_governance.py --project devpilot-m1-20261116
python3 deploy/m5/fixture.py --project devpilot-m1-20261116 --remove
```

夹具增开三个带`devpilot.m5-fixture=true`标签的容器，共享独立网络命名空间，绑定宿主loopback38090/38091/39090；两个Java实例640MiB各一，持久HTTP fixture128MiB。fixture中的Python标准库HTTP/SQLite只计数远端请求，不属于产品存储，也没有真实GitHub令牌。fixture地址由显式配置限制为127.0.0.1，生产适配器固定`https://api.github.com`。

验收包含Java实际kill/restart、响应丢失、双实例、不可见结果、撤权/拒绝/取消/到期、source/hash/tenant负例；到期夹具调整本动作expiry或持MySQL行锁跨过短deadline，未修改operation消费事实。最后启用B夹具的自动调度，确认五个不允许仓库的动作不阻塞允许仓库；正常部署没有启用fixture。结果位于被忽略的`deploy/m1/runtime/m5-verification.json`，不是健康探针，勿在正常任务环境随意运行。

`fixture.py --automatic-b`仅重建带标签的B容器用于定向调度验证；`--remove`只移除三个带标签容器，保留计数库供复核，不清空MySQL/Redis/RabbitMQ或其他项目。失败时同样使用remove收尾。历史旧镜像保留，不删除卷。

## 真实writer配置入口

本批没有启用或验收真实GitHub写入。操作者后续在受忽略的Java私有env中配置 `DEVPILOT_GITHUB_WRITER_ENABLED=true`、`DEVPILOT_GITHUB_WRITER_UNLOCKED=true`、`DEVPILOT_GITHUB_WRITE_REPOSITORIES=owner/test-repo` 与独立 `DEVPILOT_GITHUB_WRITE_TOKEN`，再重建Java容器。默认官方API；不得把fixture模式用于公网。`DEVPILOT_GOVERNANCE_AUTODISPATCH`默认true，批准后自动推进；关闭时仅申请人显式resume。

审批有效期默认86400秒（`DEVPILOT_APPROVAL_TTL_SECONDS`），claim默认30秒（`DEVPILOT_GOVERNANCE_CLAIM_SECONDS`）；测试claim2秒。消费后崩溃即使尚未发网络也不重发，需只读核对/人工处理，不把UNKNOWN改回PREPARED。

恢复备份时必须保持writer关闭且unlock=false，先核对外部事实；新架构备份恢复禁写演练属于M7。本批不声称生产exactly-once、HA或P3质量通过。

接口与前端交接：[M5治理契约](../../docs/architecture/M5_GOVERNANCE_API.md)。
