# MyBatis-Plus 阶段一执行记录

2026-11-17，分支 `feat/java-control-plane-python-engine`。以当前未提交工作树为基线，保留前端适配、3MiB知识上传及会话软删除改动。本批仅迁移Java持久层，数据库仍为V11，Python和公共API沿用现有实现。

## 实现

- 引入 `mybatis-plus-spring-boot4-starter:3.5.18`，解析得到MyBatis3.5.19、MyBatis-Spring4.1.0、Spring JDBC7.0.10、HikariCP7.0.2。Boot仍为4.1.2，共存期保留显式JDBC starter。
- `persistence/MybatisConfiguration`集中扫描4个Mapper，对应4份XML。具名record位于 `persistence/row/`；复合主键查询/更新明确绑定完整作用域，不使用不支持复合主键的通用CRUD。
- 4个Controller的原18处数据库访问迁入Mapper，新增ProductQueryService、KnowledgeQueryService、McpService和ConversationService。任务/会话列表、观测统计、知识元数据和MCP检查记录已使用Mapper。知识发布、任务写入、审批、配额等仍使用JDBC，留给阶段二。
- 同一个DataSource和Spring事务管理器协调Mapper/JDBC。Mapper采用STATEMENT本地缓存、禁用二级缓存、默认SIMPLE executor。日期继续使用Timestamp，JSON字段继续使用String，并显式组装原snake_case响应，保留null和真实0。
- 删除事务移入ConversationService，锁序仍为credential（Mapper）→project（AuthorizationService/JDBC）→session（Mapper）。软删除、重复删除及已删除会话不可续聊的语义保持一致。

## 定向验证

构建命令（需加载本机忽略的runtime环境变量，测试URL必须指向隔离库）：

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp '-Dtest=MybatisCoexistenceIntegrationTest,KnowledgeUploadTest,GovernanceSnapshotTest,GitHubIssueWriterTest,WebhookVerifierTest' package
```

15项通过，其中4项新增真实MySQL测试在独立 `devpilot_mybatis_phase1` 库运行，不启动任务发布器或worker，测试fixture完成后删除：

1. 同一个DataSource/事务管理器；Mapper写与JDBC写一起回滚；Mapper读→JDBC更新→Mapper读即时可见；反向写回滚。
2. Mapper的FOR UPDATE在提交/回滚前阻塞独立JDBC连接更新。
3. 任务、会话、项目、知识列表及统计与原JDBC序列化结果一致，覆盖中文/emoji/CRLF、微秒时间、可空outcome/usage/平均耗时、真实0、分页末页和tenant/project/user过滤。
4. 删除事务先持有原锁序，续聊等待后得到404且没有新增任务；重复删除仍成功。

独立Java应用已从原V11业务库启动。升级前留存的12个真实前端BFF响应与升级后逐项相同，覆盖me、任务筛选/分页、会话分页、insights、知识分页/index及MCP服务器/调用记录。额外执行MCP发现/检查并核对最新检查记录已持久化。本批没有进行浏览器点击验收。

真实前端BFF复验全部通过：

- `conversation_delete.py`的6组检查：CSRF及本人/项目/租户边界、重复删除、重新分页隐藏、保留任务中心和receipt、拒绝旧session续聊、READER删除本人历史。
- `knowledge_upload_3mib.py`：3MiB+1拒绝，3MiB上传和幂等冲突校验，50.47秒完成发布，完整原文及SHA256一致；6次连续尾部检索、4次并发检索，证据片段有界且来自原文；无OOM；删除作业发布成功，测试项目停用。
- Compose的10个服务均running，5个配置了健康检查的服务均healthy。新jar SHA256为 `fc069061ee1bb174d3f29928892c9b4fd1f41e8a98b7fc2d3a8ef49f30aaf8ba`。

机器证据见 [MYBATIS_PHASE1_20261117.json](evidence/MYBATIS_PHASE1_20261117.json)。验收仅使用离线fixture/既有mock，不新增付费模型调用或GitHub写入。

## 部署与回退

VM沿用 `devpilot-m1-20261116` Compose项目，只重建/替换control-plane应用。主环境GitHub writer/Webhook仍关闭，未新增付费模型调用或真实GitHub写入。

- 升级前镜像：`devpilot-control-plane:before-mybatis-phase1-20261117`。
- 升级前jar：VM `deploy/m1/runtime/control-plane-before-mybatis-phase1.jar`。
- 新jar：VM `deploy/m1/runtime/control-plane-mybatis-phase1.jar`，运行镜像仍由Compose标签 `devpilot-control-plane:m6` 引用。
- 回退时将备份镜像重新标记为 `devpilot-control-plane:m6`，仅重建control-plane容器；表结构及数据卷无需回退。
- 依赖、构建、测试及服务日志在本地/VM忽略目录 `deploy/m1/runtime/mybatis-*`。环境文件含密钥，保持gitignore，不加入验收附件。

收尾静态扫描确认4个Controller无业务SQL和JdbcTemplate入口；4份Mapper XML共18条语句。阶段二继续替换余下18个生产类的145处数据库调用，本批不改这部分SQL或事务边界。

实施时的测试调整：首轮事务测试曾连接共享控制库，任务fixture的Outbox被现有发布器处理，导致用量fixture的sequence主键冲突。随后改用独立测试库并加入库名检查，最终15项检查全部通过；真实BFF验收仍连接现有应用。首轮失败不作为迁移成功证据。
