# M0 技术基线与隔离环境验收

日期：2026-11-16（Asia/Shanghai）。状态：**M0完成**。双平台技术门禁、独立审查修正与隔离环境收尾均已完成，M1尚未开始。

## 交付范围

本阶段只完成 `2026-11-16-control-plane-engine-roadmap.md` 的 Task 1（M0），不执行M1契约/产品骨架。旧架构保存提交和标签不变，当前在 `feat/java-control-plane-python-engine` 上工作。

新增内容：独立Python兼容探针/锁文件、Java测试工程、仅供M0的Compose/初始化/Linux运行工具、运行环境要求和 [ADR-0001](../adr/0001-runtime-and-storage-baseline.md)。原backend/frontend产品实现及旧数据库未改。

## 实际环境

| 项目 | 实测 |
|---|---|
| VM | 192.168.88.128；Ubuntu24.04.4；4vCPU；约8GiB RAM |
| Docker | Engine29.6.1/API1.55；Compose5.3.1 |
| M0目录/project | `/home/lqtoday/devpilot-m0-20261116` / `devpilot-m0-20261116` |
| 数据库 | 新MySQL8.4.13实例；devpilot_m0_control/devpilot_m0_engine，分账号 |
| 消息/缓存 | 新RabbitMQ4.4.0、新Redis8.10.3，均固定镜像digest |
| Java客户端 | Windows11，Java21.0.11，Maven3.9.16，Boot4.1.2 |
| Python | Windows/Linux均3.13.9；Agno3.1.12；FastEmbed0.9.1；LanceDB0.41.0 |

原宿主机9个已有容器另行记录ID，M0不复用其3306/6379、资料或凭据。M0三个服务端口只在VM回环监听，通过SSH访问。临时Docker API隧道仅监听客户端回环，未开放daemon公网TCP。

## 门禁与证据

| 门禁 | 结果 | 证据位置 |
|---|---|---|
| Windows完整Python probe suite | 11 passed、1 skipped，77.71秒，退出0 | 本机 `artifacts/m0-20261116/python-windows-final3.log` |
| Linux完整Python probe suite | 12 passed，37.56秒，退出0 | VM `evidence/linux-probes-final3.log` 和 `.exit`；日志已取回本机同目录 |
| Java完整测试工程 | 4 tests，0失败/错误/跳过；BUILD SUCCESS | 本机 `artifacts/m0-20261116/java-final.log` |
| Maven固定依赖树 | 成功，Boot BOM与驱动版本已提取 | 本机 `artifacts/m0-20261116/java-dependency-tree.log` |
| Python共享依赖比对 | 与旧backend共享包无版本漂移；仅新增PyMySQL/probe项目 | 新 `tests/probes/uv.lock` 与旧 `backend/uv.lock` 对比 |
| Ruff/format/lock | 检查通过，提交前再核对最终文件 | 本轮实际命令/交付说明 |
| VM容器隔离与收尾 | 原9个容器ID一致且运行；M0三个服务已停止，临时容器无残留；保留卷和证据 | VM `evidence/cleanup.json`，已取回本机 |
| 独立代码审查 | 无原始Critical/Important阻断；一项权限建议提升定级后RED→GREEN修复；一项非阻断待办保留 | [审查记录](M0_REVIEW.md) |
| Windows shell检出 | autocrlf=true时由17行CRLF修正为0行CRLF/17行LF | `.gitattributes`及实际Git过滤检查 |

本机与VM复制完整性核对：模型缓存tar SHA256为`4f7c1a7bfebe0245dff39a2a607c5561c46de3ee46d6334dd9e8d9be3b9b5c40`；两份关键Python测试和uv.lock的文件hash在两端一致。本地hash仅关联本次测试版本，不是防篡改签名。

审查修正后的bootstrap与权限测试文件hash也已在本机/VM核对一致。机器可读结果与最终探针文件hash见 [验证清单](evidence/M0_VERIFICATION.json)。唯一跳过是Windows无法验证Unix目录权限，Linux对应测试已执行通过。上述耗时仅为本轮复现记录，不是跨平台性能对照。

Python完整套件包含：

1. 原生session/run/memory的跨独立进程读取、中文/换行往返。
2. Memory更新、删除、指定owner过滤。
3. control/engine账号跨库SELECT和CREATE拒绝。
4. JSON快照的事务回滚与新连接读取。
5. 错误schema下SDK写入返回None的实际行为。
6. 有效schema配合真实CHECK拒写时，既有MemoryStore写后核验拒绝假成功。
7. 无模型原生Workflow的run持久化。
8. 新索引构建失败不替换已发布版本。
9. 发布新版后旧索引仍可读。
10. 两个独立读进程在打开同一不可变索引后通过屏障会合并查询。
11. bootstrap重复执行不轮换凭据且正确处理只读init脚本。
12. Linux下预先存在0755 runtime目录时，写秘密前强制收紧为0700，生成凭据文件600、init脚本444。

Java四项检查分别覆盖：Security/JDBC/Flyway/中文读写、Redis会话保存与撤销、RabbitMQ发布确认/中文收取、远程Testcontainers创建/exec/清理。

## 发现的问题及处理

| 问题 | 证据与处理 |
|---|---|
| MySQL init.sql不可读 | 容器mysql UID无法读取宿主0600绑定文件；改为0700私有父目录内0444文件，并修复bootstrap重复运行 |
| 初始化失败残留socket | 只重建M0的mysql容器，保留新建数据卷；幂等初始化SQL补齐账号与库，没有删除其他资源 |
| session不自动持久runs | 安装源码与独立进程读取确认；显式upsert_run，并另测原生Workflow自动保存路径 |
| SDK写入失败不一定抛异常 | 实际返回None；保留写后核验，原生run与应用Outbox的事务边界写入ADR与总体设计 |
| 旧Knowledge查询独占锁 | 双读进程真实失败；M0只验证不可变generation的LanceDb读取方案，未改变旧产品策略 |
| RabbitMQ4.4拒绝旧式临时队列 | 实测deprecated transient_nonexcl_queues错误；改为持久队列并显式清理，不开启弃用功能 |
| Linux1536MiB不足 | Docker记录OOM事件，probe返回247；隔离额度改为2560MiB再运行，旧服务配置不变 |
| MySQL CHECK名称需库内唯一 | 双平台共用M0库时重复固定约束名失败；改为由唯一测试表名前缀生成，不删除其他测试数据 |
| 预先存在的目录权限 | 独立审查后以真实Linux0755反例复现；显式chmod0700，再跑完整双平台套件通过 |

所有旧失败日志继续保留。`.final3`表示包含审查修正的真实最终复验版本，不把前序失败记成通过。M0三个数据服务已正常停止，SSH临时转发已关闭；旧项目运行不受替换或停止操作影响。

## 验收边界与下一入口

- 这是兼容性与存储可行性验收，不是完整新架构、产品RBAC或跨机器HA验收。
- 本地embedding真实执行，无外部LLM调用，无GitHub写入。
- Memory owner过滤不是可信多租户认证证明；租户授权由M1实现。
- 索引测试未移植完整混合检索/删除失效策略，也未证明跨机器共享文件正确。
- 快照测试未完成ContextManager迁移；原生SDK事务与应用Outbox事务分离，M3必须测试对应崩溃窗口。
- Java日志保留Ryuk禁用、公有镜像无本地Docker认证配置、纯测试工程空JAR的提示；本阶段不把这些提示改成产品安全保证。
- 非阻断待办：reader超时后增加finally强制回收；正常通过路径的两个reader均退出，本轮无残留，详见审查记录。
- Python原backend/frontend完整套件未重跑：本轮无其产品实现变更，执行的是完整新增probe工程及Java测试工程。
- P2历史通过与P3冻结语义验收未通过的边界保持不变。

M0最终门禁通过后，下一步为M1 Task 2：冻结跨语言schema/样例、状态接收规则和幂等契约，再进入服务骨架。用户本次仅授权M0，不自动跨阶段。
