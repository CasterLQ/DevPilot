# MyBatis-Plus 第二阶段执行记录

2026-11-17，分支 `feat/java-control-plane-python-engine`。延续第一阶段当前工作树，保留既有前端、3MiB知识上传和会话软删除实现。本批完成余下Java业务数据库访问迁移，公共API、消息契约和Flyway V11表结构沿用现有定义。

## 持久层迁移

| Mapper | 原业务访问数 | 覆盖范围 |
|---|---:|---|
| CredentialMapper | 2 | Bearer认证、凭据有效性复核 |
| AuthorizationMapper | 1 | 具名ProjectAccessRow、当前权限/版本及项目锁 |
| TaskMapper | 19 | 任务幂等准入、session/attempt/grant、命令/审计、取消及报告 |
| ExecutionMapper | 27 | 执行授权、Inbox/事件投影、报告、持久SSE与补读 |
| OutboxMapper | 4 | SKIP LOCKED领取、确认、租约过期和同消息重投 |
| ResourceJobMapper | 28 | 资源初始化、作业准入/发布、授权和资源Outbox |
| GovernanceMapper | 37 | 来源绑定、预览、审批、许可消费、账本及核对恢复 |
| QuotaMapper | 15 | UTC日额度、复合主键锁、预留与结算 |
| WebhookMapper | 9 | delivery去重、可信绑定、原子创建任务 |
| DiagnosticsMapper | 3 | 按项目聚合任务、Outbox和Webhook统计 |

原18个类的145处调用均有Mapper落点，加上第一阶段4个入口的18处访问，两阶段共覆盖原22个类的163处业务访问。重复SQL合并后共有14份Mapper XML、155条语句；固定分支/foreach替代原动态字符串拼接，所有值通过 `#{}` 绑定。生产源码中的JdbcTemplate/NamedParameterJdbcTemplate/JdbcClient、`jobs.db`、`store.db`及业务SQL字符串清零。[145处迁移落点与SQL指纹](evidence/MYBATIS_PHASE2_MAPPING_20261117.json)记录各调用原属类、Mapper方法及结果投影。

数据库查询返回具名record，复合主键查询和状态竞争继续使用显式SQL。数据库JSON保留String、二进制字段保留byte[]、时间保留Timestamp/Date；HTTP和消息按原snake_case字段组装。审批/资源/配额中原有事务范围、锁顺序和条件更新保持一致，外部HTTP仍在原边界调用。

已移除顶层显式JDBC starter，继续通过MyBatis-Plus Boot4 starter及Flyway传递获得Spring JDBC事务支持和Hikari数据源。依赖解析确认Boot4.1.2、MyBatis-Plus3.5.18、MyBatis3.5.19、MyBatis-Spring4.1.0、Spring JDBC7.0.10、HikariCP7.0.2；未新增第二数据源或事务管理器。

## 定向验证

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp '-Dtest=MybatisCoexistenceIntegrationTest,KnowledgeUploadTest,GovernanceSnapshotTest,GitHubIssueWriterTest,WebhookVerifierTest' package
```

17项通过，其中真实MySQL测试连接独立 `devpilot_mybatis_phase1` 库：混合事务/回滚、Mapper缓存可见性、跨连接行锁、HTTP字段兼容、会话删除竞争，以及新增的配额并发/UNKNOWN/null/真实0/Redis失败回滚、Webhook与任务/Outbox共同提交/撤权回滚。

额外静态审查核对142处固定/锁定查询的原SQL、参数顺序和结果类型，以及3处动态治理筛选/调度查询；静态审查未代替运行验收。

VM已从原V11库启动新Java应用，12个真实BFF响应与升级前逐项一致，MCP检查持久化和发现通过。审批夹具发现直接返回byte[]被MyBatis-Plus当作多行数组处理，已将TaskMapper/GovernanceMapper的原命令读取改为 `CommandPayloadRow(byte[] payload)`；新增真实MySQL断言逐字节比较原BLOB。后续部署使用修正包，不采用首轮失败作为通过证据。

修正包的VM复验已通过：

- M5治理夹具20组：审批待恢复、重启、响应丢失、远端完成后进程退出、双实例并发、UNKNOWN只读核对、晚取消、撤权/过期/哈希变更和默认禁写。POST仅发送本地HTTP夹具，各操作最多一次；临时容器已移除。
- `mybatis_phase2_runtime.py`：并发相同幂等键只创建一个任务，Java→RabbitMQ→真实Agno离线mock→事件投影→报告闭环成功，5次mock调用；报告原始BLOB/SHA256一致，持久SSE游标重连正常；过期Outbox领取重投相同消息字节，模型调用数保持5次。创建的测试会话已软删除，任务审计保留。
- `conversation_delete.py`的6组检查通过：CSRF/本人/项目/租户边界、重复删除、分页隐藏、任务保留、拒绝旧session续聊和READER本人删除。
- `knowledge_upload_3mib.py`通过：3MiB+1拒绝，3MiB真实BFF上传/幂等/发布48.54秒，全文及哈希一致；6次连续检索、4次并发检索，无OOM；测试文档已删除、测试项目已停用。
- ADMIN诊断返回原统计字段和quota摘要，DLQ项目归属仍为null；主环境Webhook实测503关闭。10个正式服务均running，配置了健康检查的5个服务均healthy。

验收机器证据见 [MYBATIS_PHASE2_20261117.json](evidence/MYBATIS_PHASE2_20261117.json)。本批没有付费模型调用或真实GitHub写入，人工审批通过HTTP夹具模拟，浏览器点击验收仍独立进行。

验证取舍：M2/M6完整故障脚本会停止共享worker，本批采用隔离MySQL服务测试、带标签的治理夹具和上述单任务冒烟验证本次变更，不重复整套M2/M6故障矩阵。首次运行新增冒烟脚本时误用了引擎表名 `model_call_usage`，已改为现有 `m3_model_call`；通过 `--idempotency-key` 复用此前已完成的任务，继续验证Outbox，未重复执行工作流。

## 部署与回退

VM目录 `/home/lqtoday/devpilot-m1-20261116`，Compose项目 `devpilot-m1-20261116`。本批仅升级control-plane，Python和基础设施镜像保持原版本，主环境writer/Webhook默认关闭。

- 回退镜像：`devpilot-control-plane:before-mybatis-phase2-20261117`。
- 回退jar：VM `deploy/m1/runtime/control-plane-before-mybatis-phase2.jar`。
- 发布jar：VM `deploy/m1/runtime/control-plane-mybatis-phase2.jar`，Compose运行标签仍为 `devpilot-control-plane:m6`。
- jar SHA256：`8cc8e70ac7a2b3810307bea61ce2d25ea669d88119c958a90e1013fd7523b133`；运行镜像：`sha256:a7402480fd7639b9ca6cd40f93ba1d1a9cbeedb15f67d60e7a4021f6b91e1c14`。
- 构建、测试、依赖树和服务日志位于本地/VM忽略目录 `deploy/m1/runtime/mybatis-phase2-*`。密钥环境文件继续留在runtime私有目录。
- 回退应用时重新标记备份镜像为Compose运行标签，再仅重建control-plane容器；V11表和数据卷不变。

治理验收夹具新增 `DEVPILOT_ACCEPTANCE_CONTROL_IMAGE` 版本选择，默认仍为原m5镜像；本轮显式选择新m6标签，避免运行旧实现冒充迁移验证。夹具故障注入限定其带标签的两个Java实例，不停止共享worker。
