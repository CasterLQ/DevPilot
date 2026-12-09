# DevPilot MyBatis-Plus 两阶段迁移计划

> 执行方式为当前对话逐项实施。阶段一允许 JdbcTemplate 与 Mapper 共存，阶段二完成 Java 业务持久层替换。每阶段有独立部署和验收节点。

日期为2026-11-17。阶段一已完成实现、15项定向检查和VM部署，12个真实BFF接口响应逐项一致；上传与会话删除复验见[执行记录](../../architecture/execution/MYBATIS_PHASE1_20261117.md)。阶段二已完成全部业务持久层替换、17项定向检查和VM链路复验，见[第二批记录](../../architecture/execution/MYBATIS_PHASE2_20261117.md)。

**Goal** 将 Java 控制面的业务数据库访问统一到 MyBatis-Plus 和自定义 MyBatis Mapper，沿用当前 API、数据和业务事务语义。

**Architecture** Controller 调用业务 Service，Service 协调 Mapper、Spring 事务与外部服务。单主键常规 CRUD 按需使用 BaseMapper，复合主键、关联查询和状态竞争使用自定义 SQL。共存期由同一个 DataSource 和事务管理器协调两套访问方式。

**Tech Stack** Java21、Spring Boot4.1.2、MyBatis-Plus3.5.18、MyBatis-Spring4.1.0、MySQL、HikariCP、Flyway。

**Spec** 本轮用户确认的两阶段要求，以及原设计 `docs/superpowers/specs/2026-11-16-control-plane-engine-design.md` 的事务、幂等和权限约束。原设计中 Spring JDBC 的实现选择由本计划逐步替换。

## 迁移前基线（阶段一开始前）

按2026-11-17迁移前工作树静态扫描，22个生产类涉及数据库访问，16个类直接导入 JdbcTemplate，另外6个通过 `jobs.db` 或 `store.db` 访问。合计163处数据库调用表达式，该数字为迁移前源码扫描口径；执行后的状态见两批记录。

| 当前类，路径相对 `devpilot-control-plane/src/main/java/com/devpilot/control/` | 调用数 | 阶段 |
|---|---:|---|
| `resource/ProductQueryController.java` | 9 | 一 |
| `resource/KnowledgeController.java` | 4 | 一 |
| `resource/McpController.java` | 2 | 一 |
| `resource/ConversationController.java` | 3 | 一 |
| `security/CredentialService.java` | 2 | 二 |
| `project/AuthorizationService.java` | 1 | 二 |
| `resource/ResourceAuthorizationController.java` | 1 | 二 |
| `execution/ExecutionAuthorizationController.java` | 2 | 二 |
| `task/TaskApplicationService.java` | 19 | 二 |
| `execution/TaskProjectionService.java` | 23 | 二 |
| `event/TaskStreamController.java` | 2 | 二 |
| `messaging/OutboxPublisher.java` | 4 | 二 |
| `resource/IndexJobService.java` | 15 | 二 |
| `resource/ResourceJobDispatcher.java` | 12 | 二 |
| `governance/GovernanceStore.java` | 10 | 二 |
| `governance/ProposalService.java` | 9 | 二 |
| `governance/ApprovalService.java` | 5 | 二 |
| `governance/OperationService.java` | 12 | 二 |
| `governance/OperationDispatcher.java` | 1 | 二 |
| `quota/QuotaService.java` | 15 | 二 |
| `integration/github/webhook/WebhookService.java` | 9 | 二 |
| `ops/DiagnosticsController.java` | 3 | 二 |

阶段一迁移4个业务入口的18处调用，阶段二覆盖余下18个类的145处调用。共同使用的表可以由不同用途的 Mapper 访问，每个业务写入操作只由当前采用的实现执行一次。

## 统一约定

### 依赖与事务

- 起始版本固定为 `com.baomidou:mybatis-plus-spring-boot4-starter:3.5.18`。2026-11-17 已读取 Maven Central POM，包含 MyBatis-Spring4.1.0 和 Spring Boot JDBC starter。完整依赖解析、应用启动和事务互操作由阶段一验证。
- Maven 只引入 MyBatis-Plus 的 Boot4 starter，Spring Boot BOM继续管理Spring和连接池依赖。
- 共用现有 Hikari DataSource、PlatformTransactionManager 和 TransactionTemplate。`@Transactional` 的传播、异常回滚和现有锁序保持原业务定义。
- 设置 `mybatis-plus.configuration.local-cache-scope=STATEMENT`、`cache-enabled=false`、`map-underscore-to-camel-case=true`。明确关闭Mapper二级缓存，避免JdbcTemplate更新后同事务Mapper重复查询读到会话缓存。
- 使用默认 SIMPLE executor，状态变更即时执行并返回影响行数。Mapper采用Spring注入的代理。
- 每个阶段结束时都需支持从已有V11数据库启动。Flyway继续负责表结构版本，迁移目标为现有schema的映射适配。

### 数据映射与接口

- Mapper返回命名明确的实体或查询记录。业务接口的JSON对象/集合继续按现有契约组装。
- 时间字段先按现有 `java.sql.Timestamp`、`java.sql.Date` 及现有响应格式映射。校验UTC日期、微秒精度和前端需要的时间字符串。
- 可空数字、Boolean和计量字段使用包装类型。COUNT/SUM使用明确整数类型，缺失usage、issue_number等仍可返回null。
- JSON数据库字段优先映射为原始String，消息/报告BLOB映射为byte[]，继续使用现有Jackson3工具解析和输出。协议指纹、报告hash及审批hash沿用现有字节和规范化规则。
- 单主键实体的ID采用现有应用生成值。复合主键表的查询/更新绑定完整tenant、project、user、日期或版本等实际主键。
- XML中的值用`#{}`绑定。动态筛选使用固定分支，排序沿用现有白名单及确定顺序。
- `claim_token=NULL`、`actual_tokens=NULL`、撤销标记和状态竞争采用显式更新SQL，并检查实际影响行数。
- 会话软删除的列表过滤、本人重复删除和任务中心保留规则由明确SQL表达。
- 分页先保留现有limit/offset及显式count，核对多表聚合总数和末页。BaseMapper在明确单主键/作用域的常规场景使用。

### 变更与验收边界

- 当前分支包含前端适配、3MiB知识修复和会话删除改动，实施以当前工作树为基线，保留已有内容和暂存状态。
- 对外API、前端DTO、Python服务、消息契约和表的主外键继续沿用现有定义，必要的映射修正在Java内部完成。
- 每阶段交付可运行的Java包和VM验收结果。运行实例升级前记录镜像、jar和依赖版本，以支持Java应用镜像回退。
- 自动集成采用mock provider和隔离样本，真实外部写入沿用现有人工审批流程。运维脚本中的暂停worker、停Redis等步骤先核对作用范围，故障注入使用独立验收实例。
- 定向回归覆盖下述实际风险，沿用已有脚本和证据。已有前端旧契约测试失败状态仍在执行记录中可见。

## 阶段一，共存并迁移常规入口

### 1. 接入与最小事务验证

修改 `devpilot-control-plane/pom.xml` 和 `src/main/resources/application.yml`。新增 `persistence/MybatisConfiguration.java`，集中Mapper扫描及必要配置。Mapper XML放在 `src/main/resources/mapper/`。

- [x] 引入Boot4 starter，执行依赖树检查，确认同一套Spring/MyBatis依赖及现有Hikari数据源。
- [x] 新增真实MySQL集成测试 `src/test/java/com/devpilot/control/persistence/MybatisCoexistenceIntegrationTest.java`。用隔离fixture记录验证“Mapper写入+JdbcTemplate写入+抛异常”同时回滚，并验证同事务先Mapper读、再JdbcTemplate更新、再Mapper读能看到更新。
- [x] 验证反向组合的读取与写入，以及 `FOR UPDATE` 在事务提交前仍阻塞另一连接更新。
- [x] 执行上述测试并完成独立应用启动。记录依赖解析结果，再进入业务迁移。

本项给出一个能与现有数据库访问共同提交/回滚的Mapper运行基线。

### 2. 任务/会话/基础观测查询

新增 `persistence/mapper/ProductQueryMapper.java`、`mapper/ProductQueryMapper.xml`、`persistence/row/ProductRows.java`、`resource/ProductQueryService.java`。修改 `resource/ProductQueryController.java`。

Mapper方法边界包括 `listProjects(tenantId,userId)`、`findTasks/countTasks(TaskQuery)`、`findConversations/countConversations(ConversationQuery)`、`findVisibleSession(...)`、`taskTotals(...)`、`taskDurations(...)`、`usageEvents(...)`。Query记录明确保存作用域和已校验筛选参数，列表页/统计行返回具名记录。

- [x] 先增加JSON兼容回归，覆盖任务/会话列表、过滤、空集合、总数、created_at/updated_at、null usage及真实0。
- [x] 把该Controller的9处SQL迁入Mapper，HTTP参数和权限检查保留在相应入口/Service。
- [x] 保留 `task:read` 授权调用与本人过滤，AuthorizationService在本阶段继续采用原实现。
- [x] 对照迁移前响应和实际数据，核对同名ID在不同租户/用户下的隔离、分页末页及已删除会话404。

### 3. 知识元数据与MCP检查记录

新增 `persistence/mapper/KnowledgeQueryMapper.java`、`persistence/mapper/McpCheckMapper.java`、对应两个XML，查询模型放在 `persistence/row/ResourceRows.java`。新增 `resource/KnowledgeQueryService.java`、`resource/McpService.java`，修改两个Controller。

知识Mapper提供 `listDocuments/countDocuments(...)`、`documentExists(...)`、`recentJobs(...)`。MCP Mapper提供 `latestCheck(tenant,project,user)` 和 `insertCheck(ResourceCheck)`。

- [x] 迁移知识Controller的4处SQL、MCP Controller的2处SQL。
- [x] 保留 `IndexJobService.initialize/call` 的现有初始化、授权前后复核及内部HTTP调用顺序。
- [x] 实测知识列表、索引状态、作业终态、文档读取、MCP发现/检查历史。验证3MiB文档的完整读取和检索片段。

### 4. 会话删除及阶段一交付

新增 `persistence/mapper/ConversationMapper.java`、`mapper/ConversationMapper.xml` 和 `resource/ConversationService.java`。修改 `resource/ConversationController.java`。Controller仅负责请求/返回，删除事务移入Service。

Mapper方法为 `lockCredential(tenant,user,credential)`、`lockOwnedSession(tenant,project,user,session)`、`markDeleted(tenant,project,user,session)`。其中授权项目锁仍调用原AuthorizationService，形成真实的JDBC/Mapper混合事务。

- [x] 复用会话删除验收，验证CSRF、本人范围、重复删除、跨用户/项目/租户、READER本人删除和分页隐藏。
- [x] 补充删除与续聊竞争，验证同一credential→project→session锁序，最终结果由事务先后决定，已删除会话的新续聊不能入库。
- [x] 更新调用清单，阶段一目标4个Controller中业务SQL迁移完成。
- [x] 构建并部署Java，执行真实前端BFF到Java的查询、知识和会话删除冒烟。

**阶段一完成条件** Mapper与JdbcTemplate共同事务/回滚及缓存可见性通过，4个入口的HTTP响应和权限隔离通过，3MiB知识和会话删除仍可用。交付一个已经使用MyBatis-Plus并且继续运行既有关键写链路的版本。

## 阶段二，完成业务持久层替换

所有新增Mapper继续放在 `persistence/mapper/`，XML与具名查询模型分别放在 `resources/mapper/`、`persistence/row/`，按下列业务组组织。

### 1. 认证、授权及执行许可

新增 `CredentialMapper`、`AuthorizationMapper`，与阶段一ConversationMapper中的凭据锁查询复用一致的定义。具名返回模型包括 `CredentialRow`、`ProjectAccessRow`、`ExecutionGrantRow`。

迁移 `CredentialService`、`AuthorizationService`、`ResourceAuthorizationController`、`ExecutionAuthorizationController` 的6处调用。同步更新所有 `auth.project()` 消费者，采用具名项目/角色/版本字段。

- [x] 验证有效期、停用、项目成员撤销、跨租户同名ID及服务身份边界。
- [x] 验证配额、任务准入、资源作业和writer在关键边界重新读取当前授权。

### 2. 任务写入、事件、报告与消息投递

新增 `TaskMapper`、`ExecutionMapper`、`OutboxMapper`。迁移 `TaskApplicationService`、`TaskProjectionService`、`TaskStreamController`、`OutboxPublisher` 的48处调用。

方法边界包含任务幂等记录查询/创建、会话锁定、尝试/许可写入、Inbox去重、事件序号及报告持久化、Outbox单条领取/确认/释放。返回类型明确区分记录不存在、允许null的字段和影响行数。

- [x] 保留提交任务、session、grant、Outbox、audit同一事务的原子性。
- [x] 保留 `FOR UPDATE SKIP LOCKED`、claim_token、到期时间和消息ID，确认发布与回写之间的现有恢复行为。
- [x] 保留SSE游标及事件顺序、重复/乱序事件处理、取消和迟到结果约束。
- [x] 使用定向并发和故障样本验证相同幂等键只创建一个任务，Outbox同一消息ID重投，断线GET补读与报告精确字节hash一致。

### 3. 知识资源发布与作业授权

新增 `ResourceJobMapper`，迁移 `IndexJobService`、`ResourceJobDispatcher` 的27处调用。与阶段一查询Mapper共用知识元数据实体，业务Service持有发布事务。

- [x] 保留作业/资源Outbox同事务，保持每项目单活动作业及相同请求指纹。
- [x] 保留上传/删除/重建的版本发布、blocked/grant撤销、旧索引继续服务的现有规则。
- [x] 保留3MiB请求/响应边界和资源JSON原文，查询排序只投影实际需要的字段。
- [x] 执行 `knowledge_upload_3mib.py`，验证上传、全文hash、连续/并发搜索、删除发布与无OOM。Python沿用已经部署的修复版本。

### 4. 审批、配额、Webhook与诊断

新增 `GovernanceMapper`、`QuotaMapper`、`WebhookMapper`、`DiagnosticsMapper`，迁移治理5个类、QuotaService、WebhookService、DiagnosticsController的64处调用。

- [x] 治理保留双方凭据复核、version/hash、审批许可消费、dispatch_count和operation标记。写入SQL检查原先的全部状态条件及影响行数。
- [x] UNKNOWN/DISPATCHING的处理继续遵循既有只读核对，HTTP外部调用保持现有事务边界。
- [x] 配额保留TENANT→PROJECT锁序、同call幂等、UTC自然日、null usage、UNKNOWN保留和结算幂等。
- [x] Webhook保留delivery、task、Outbox同事务，以及可信映射和身份撤销后回滚。
- [x] 诊断继续返回原统计字段、计数与DLQ归属null。
- [x] 复用M5/M6隔离fixture验证关键并发/未知结果/撤权行为，并增加必要的null清空与JSON hash映射回归。

### 5. 收尾与阶段二交付

- [x] Java生产源码中业务JdbcTemplate/NamedParameterJdbcTemplate/JdbcClient直接调用清零，移除 `jobs.db`、`store.db` 等公开数据库入口。
- [x] 业务SQL统一经Mapper执行，Controller和Service的SQL字符串清零，数据库行结果使用具名模型。HTTP/消息JSON对象继续按协议需要构造。
- [x] 核对Mapper/XML对应关系、表覆盖和163处调用的迁移落点，删除已无消费者的旧访问代码。
- [x] 移除顶层显式 `spring-boot-starter-jdbc`，采用MyBatis-Plus Boot4 starter的传递依赖提供数据源与Spring JDBC事务支持。运行依赖树与应用启动核对。
- [x] 测试fixture中直接使用JdbcTemplate可以保留。框架、驱动和TypeHandler中的JDBC类型继续按职责使用。
- [x] 构建Java包，在现有V11数据库上部署，执行两阶段接口回归及必要的跨语言链路验收，记录迁移后的jar/镜像及验收命令。
- [x] 更新架构设计的数据访问选择、Java运行说明和前后端交接。

**阶段二完成条件** 22个类原有163处业务访问均有Mapper落点，业务JdbcTemplate依赖清零，现有数据库可直接启动。任务、SSE、资源、会话删除、审批、配额和Webhook验收通过。

## 验收命令与输入

各阶段单元/集成检查按实际新增类选择，MySQL事务测试连接VM隔离测试数据。当前可复用的命令与脚本如下。

```powershell
mvn -f devpilot-control-plane/pom.xml -B -ntp dependency:tree
mvn -f devpilot-control-plane/pom.xml -B -ntp -Dtest=MybatisCoexistenceIntegrationTest test
mvn -f devpilot-control-plane/pom.xml -B -ntp '-Dtest=KnowledgeUploadTest,GovernanceSnapshotTest,GitHubIssueWriterTest,WebhookVerifierTest' package
rg -n "JdbcTemplate|NamedParameterJdbcTemplate|JdbcClient" devpilot-control-plane/src/main/java
```

```bash
python3 tests/acceptance/conversation_delete.py --project <目标Compose项目> --bff-base <本机前端回环转发地址>
python3 tests/acceptance/knowledge_upload_3mib.py --project <目标Compose项目> --bff-base <本机前端回环转发地址>
```

`m1`/`m2`/`m4`/`m5`/`m6`既有脚本按相关场景选用，先检查硬编码项目名、端口、schema版本和暂停服务步骤。新Mapper回归在Java真实MySQL层覆盖，原脚本承担实际HTTP、消息和跨语言结果验证。

重点输入包括中文/emoji/CRLF、null与真实0、微秒时间、3MiB文档、同名跨租户ID、复合主键、已软删除会话、两连接竞争同审批/额度、旧lease和UNKNOWN操作。

## 部署与回退

阶段一和阶段二各保留一个可部署版本。实施前记录当前工作树和Java镜像，保留已发布的数据卷。表结构沿用V11，回退使用对应阶段的Java应用镜像，并核对事务、mapper缓存及初始化配置。共存期每个已迁移入口只注入所采用的Mapper服务，避免一次用户操作触发两条持久化路径。

## 来源与兼容性记录

- Boot4 starter及依赖规则来自 [MyBatis-Plus安装文档](https://baomidou.com/getting-started/install/)。
- 3.5.18的POM已在规划时实际读取，见 [Maven Central](https://repo.maven.apache.org/maven2/com/baomidou/mybatis-plus-spring-boot4-starter/3.5.18/mybatis-plus-spring-boot4-starter-3.5.18.pom)。
- 事务与DataSource共用规则见 [MyBatis-Spring事务](https://mybatis.org/spring/transactions.html)。
- localCacheScope、null字段与类型映射配置见 [MyBatis配置](https://mybatis.org/mybatis-3/configuration.html)。
- 复合主键的通用CRUD限制见 [MyBatis-Plus FAQ](https://baomidou.com/en/reference/question/#why-mybatis-plus-doesnt-support-composite-primary-keys-and-enforces-unique-id)。
