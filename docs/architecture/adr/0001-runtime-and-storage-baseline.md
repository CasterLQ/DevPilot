# ADR-0001：M0 运行时与存储基线

日期：2026-11-16。范围：M0 技术可行性预检；不等于新架构或生产验收。

## 上下文

用户授权在虚拟机 `192.168.88.128` 的 Docker 上执行 M0。原宿主机上已有 TraceMind、MySQL 8.0、Redis、Milvus 等容器，因此使用独立目录、Compose project、数据卷和回环端口；不复用已有数据库、密码或资料。

虚拟机实测：Ubuntu 24.04.4 LTS、Linux x86_64、4 vCPU、约 7.7 GiB RAM、根分区预检前约 32 GiB 可用；Docker Engine 29.6.1 / API 1.55，Compose 5.3.1。Windows 编译/客户端环境为 Java 21.0.11、Maven 3.9.16、Python 3.13.9、uv 0.12.15。

## 版本决策

| 组件 | 固定基线 | 验证方式 |
|---|---|---|
| Spring Boot | 4.1.2 / Java21 | 独立测试工程真实加载 Security、JDBC、Flyway、AMQP、Session Redis |
| Spring AMQP | 4.1.2 | RabbitMQ真实发布确认与收取中文消息 |
| Spring Security | 7.1.2 | 安全过滤链装配；业务RBAC留在M1验收 |
| Spring Session | 4.1.1 | Redis会话保存、读取、删除 |
| Flyway | 12.4.0 + flyway-mysql | 真实MySQL迁移及中文数据读写 |
| MySQL Connector/J | 9.7.0 | Boot BOM管理，实际连接8.4.13成功 |
| Testcontainers | 2.0.5 | 经SSH转发Docker socket创建、exec并清理独立Redis测试容器 |
| MySQL | 8.4.13 | 独立实例，两个M0库与独立账号 |
| RabbitMQ | 4.4.0 management镜像 | 独立vhost/账号，回环AMQP端口 |
| Redis | 8.10.3 alpine镜像 | 独立实例，回环端口；不复用宿主已有redis:latest |
| Python/Agno | 3.13.9 / 3.1.12 | Windows与Linux同一主/次/补丁版本，使用隔离probe项目 |
| SQLAlchemy/PyMySQL | 2.1.6 / 1.2.4 | 实际MySQL账户隔离、事务回滚、原生session/run/memory |
| 检索 | FastEmbed0.9.1 / LanceDB0.41.0 | 真实本地embedding和独立进程索引读取 |

Python probe锁文件由旧backend锁文件派生；共享包版本保持一致，仅新增probe项目与PyMySQL。旧backend锁文件和生产代码未修改。Maven依赖由固定Boot父POM管理，不使用动态版本。

## 镜像锁定

`tests/probes/infra/compose.yaml` 使用以下已实际拉取的digest：

| 镜像 | SHA256 |
|---|---|
| MySQL | `a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902` |
| RabbitMQ | `753099a19b577c322117f793f864b3129cbba96d40317221a69d73976e3c843c` |
| Redis | `7958cfbb9d152f87dadfbc89f1b0b15938f0b81ff8982feb327476f4911935c3` |
| Python3.13.9 slim-bookworm | `b685a4fa58bb19d1814d78a1ec0f0208f351452724f78b20212c984d6e124a34` |

首次拉取允许使用版本系列标签发现镜像；已运行的配置与后续复现固定digest。后续安全更新需重新预检，不永久沿用本ADR补丁。

## Agno 持久化边界

1. `MySQLDb` 必须显式设置 `db_schema` 和表名；默认schema是`ai`，不能靠URL数据库名猜测。
2. 本版本 `upsert_session` 使用 `include_runs=False`，不把传入的`session.runs`写入run表。直接操作SDK时需调用`upsert_run`；原生Workflow会分别保存，已增加无模型Workflow实测。
3. session/run方法使用SDK自己的事务，不自动加入应用SQLAlchemy事务。引擎先保存并核验原生run，再在应用事务提交执行终态/最终结果/Outbox；孤立原生run的恢复核对由M3完成，不盲重跑模型。
4. `upsert_user_memory`可记录错误并返回`None`，不总是抛异常；`get_user_memories`遇到坏schema则可能抛迁移异常。调用方不能仅靠“没有异常”宣告写入成功。
5. 保留当前MemoryStore的写后读回校验。探针使用真实MySQL CHECK约束拒绝写入，验证该策略拒绝假成功；不是mock掉数据库方法。
6. 快照预检验证了引擎库JSON保存和事务回滚，但没有宣称现有SQLite版ContextManager已经移植。schema迁移与原生表迁移归属仍须在M1/M3实现。

## LanceDB 拓扑决策

- 旧ProjectKnowledge在查询时也取得独占FileLock，双进程测试实际复现冲突；旧业务代码未改。
- M0在新的generation目录中构建真实索引，ready后发布本地指针；失败构建保留旧版本，发布新版后旧版仍可读。
- 已发布不可变索引的只读可行性通过Agno LanceDb适配器直接验证；双读进程在打开同一索引后以屏障会合，再各自查询。
- 这只证明单机文件系统上的存储层读取方案。M3/M4仍须实现只读generation视图、文件hash/删除失效校验、数据库发布资格与旧版本回收；不能直接移除旧锁后宣称完整检索迁移完成。
- 不使用同表并发drop/create，不宣称跨机器/NFS/对象存储已验证。

## 预检资源与隔离

Compose project：`devpilot-m0-20261116`；远端目录：`/home/lqtoday/devpilot-m0-20261116`。

- MySQL/Redis/AMQP仅监听VM回环33306/36379/35672，由SSH隧道访问。
- 临时Docker API转发仅监听客户端127.0.0.1:23750，远端Docker daemon未开放TCP监听。
- MySQL1GiB、RabbitMQ768MiB、Redis128MiB；Linuxprobe容器最多2560MiB/2CPU。
- 初始Linuxprobe1536MiB限制触发真实Docker OOM，不能据此声称该内存额度足够。上调只作用于新建probe容器，不调整旧服务。
- Testcontainers本轮禁用Ryuk，通过try-with-resources清理其单个临时容器；最终检查无测试残留。正式CI需要恢复自动清理或配置等价的监督清理。
- `runtime/connection.json`等生成凭据只存在VM私有目录（0700）；写入前显式收紧已有目录权限，Linux0755反例已修复验证；init.sql为容器mysql UID只读。SSH登录密码不写文件/仓库。
- M0账号在各自M0库上有DDL/CRUD权限，验证的是跨库拒绝，并非生产最小权限账号方案。

## 兼容性修正

RabbitMQ4.4拒绝已弃用的“非持久且非exclusive”队列。探针改用持久队列并显式删除；M1正式拓扑必须声明持久队列，不能通过启用弃用开关绕过。Spring AMQP Confirm为record，使用`ack()`而非已弃用`isAck()`。

MySQL首次因init.sql的宿主0600权限失败，修正为私有目录内的只读挂载文件，并修复bootstrap重复执行。失败初始化留下的容器socket通过仅重建该M0容器处理，数据卷保留，初始化SQL幂等补齐。未删除或操作其他项目资源。

收尾已正常停止M0三个数据服务并关闭临时SSH转发，卷和证据保留；Linux/Testcontainers临时容器无残留，原9个容器ID一致且运行。shell入口以窄范围.gitattributes固定LF，支持Windows检出后上传Linux复现。

## 证据与后续

实际测试结果、失败日志、资源清理和下一阶段入口见 [M0验收](../execution/M0_ACCEPTANCE.md)。本ADR允许在M0门禁通过后开始M1，不表示业务协议、RBAC、多节点调度、审批写入或P3语义质量已经完成。

参考：[Spring Boot BOM](https://docs.spring.io/spring-boot/appendix/dependency-versions/coordinates.html)、[Agno MySQL](https://docs.agno.com/database/providers/mysql/overview)、[Testcontainers运行环境](https://java.testcontainers.org/supported_docker_environment/)。具体锁定结果以实际Maven dependency tree和probe uv.lock为准。
