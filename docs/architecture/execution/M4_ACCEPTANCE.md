# M4 后端产品与资源验收

日期：2026-11-16。基线 `9363bb17b8e1b051223125149a9c61a7311d3be6`（M3），开发分支 `feat/java-control-plane-python-engine`。本批后端实施完成；前端保持独立对话，M4 整体浏览器门禁未宣称通过。

## 实现范围

- Java `resource/` 提供身份能力、本人任务/会话列表、基础观测、Knowledge、Memory、固定只读 MCP 接口。MySQL V7 管理资源元数据、作业、Outbox和检查结果；继续复用现有项目角色与在线撤权。
- Python `api/` 和 `runtime/resource_jobs.py` 使用引擎 V4 迁移持久化资源收件箱、版本文档、原生记忆请求和安全工具历史。工作流与管理接口共用原生 MySQL 记忆，未引入第二份可变正文。
- 每项目串行资源作业。Java 事务提交作业及 Outbox，带claim/到期回收的调度器经现有双向服务认证 HTTP 投递；Python持久去重，独立resource-worker构建，Java轮询READY并事务发布。分析命令/事件仍走RabbitMQ，资源操作没有扩展broker权限和拓扑。
- 新generation包含独立文档和LanceDB，FastEmbed真实构建并检查读回，完成后才提升项目配置/知识版本。构建失败保留旧发布版。删除提交即隐藏文档、阻止新任务/搜索、撤销旧执行grant；发布成功解除阻塞。
- 记忆支持请求重放、expected_version更新、删除tombstone；工作流迟到写入继续受版本约束。MCP实际stdio发现六工具，历史仅保存终态安全元数据，执行lease失效不能追加记录。
- Compose新增resource-worker角色并提供隔离卷权限迁移；API内存调整以支持真实检索。共10个服务，5个有健康检查，均运行/健康；仅Java/Python HTTP绑定loopback，数据服务没有发布宿主端口。

## 实际验收

`python3 tests/acceptance/m4_resources.py --project devpilot-m1-20261116` 在既有隔离虚拟机项目执行。真实 MySQL/Redis/RabbitMQ/Java HTTP/Python/Agno/FastEmbed/LanceDB/stdio 链路，模型与仓库快照显式 mock，**没有新增付费模型请求或GitHub写入**。

| 组 | 实际结果 |
|---|---|
| 不可变上传、检索、幂等与tenant隔离 | 新文档成功发布/检索，同key同正文重放、变更正文409；同user同project不同tenant不可读；READER写403，路径/未知密钥字段拒绝 |
| 原生记忆 | 创建重放、更新版本冲突、owner隔离、删除后记录不可见与版本递增 |
| MCP与基础查询 | 真实stdio发现六工具，检查结果持久化；READER主动检查403；无usage时null，writer能力false |
| 构建失败 | 仅验收命名空间故意损坏blob，重建失败，项目配置未提升，旧已发布索引仍可检索；随后还原blob |
| 删除与撤权 | 暂停构建/执行角色后提交删除，旧grant已撤销，新任务409、文档立即不可见；恢复构建后发布成功且检索排除文档；撤销membership后读取404 |
| 任务与产品查询联通 | 真实Agno离线模型任务SUCCEEDED；按task读回实际MCP终态记录、跨tenant历史为空，任务session过滤与会话/统计返回真实数据 |

六组全部通过。最终证据夹具 `m4-4240eba9c9`，另一tenant `m4-tenant-4240eba9c9`。脚本停止/启动仅本Compose的执行与资源角色，finally恢复；未触碰其他项目容器或清空共享数据。

收尾补齐任务情景只读的DELETE拒绝判断；重新构建部署后，用上述真实原生记忆定向确认返回422且记录/版本不变。六组主体门禁不受该拒绝分支影响，未再次运行整套门禁。验收脚本同步保留该断言。

一次夹具将用户ID写死、一次记忆断言误将同用户已有全局偏好视为本次新增记录，均修正验收脚本后重跑。最终结果见 [机器证据](evidence/M4_VERIFICATION.json)。本地 Java package（skipTests）、引擎wheel构建、Ruff/格式（沿用backend配置、100列）、锁文件检查、v1 schema与运行模型一致性和diff检查通过；部署jar/wheel与本机hash一致。复用M2/M3已通过的工程门禁，不重复全量旧测试或真实模型任务。

## 当前限制与交接

- 后端本批实施项完成；前端未改，登录/BFF切换、跨实例SSE、页面资源生命周期等仍由独立前端对话验收。接口与门禁见 [前端交接](../M4_FRONTEND_HANDOFF.md)，不能以本次HTTP门禁替代浏览器证据。
- 项目初始注册和模型/仓库受信任配置仍由操作员管理。资源入口替代初始化后的日常文档发布，不提供项目管理、覆盖编辑、任意MCP配置或远程地址。
- 删除失败保持blocked；修复后显式REINDEX恢复。旧generation和删除blob保留用于版本隔离，尚无自动回收或合规物理擦除。构建进程重启可重新构建，但未演练多节点文件共享/负载，卷仍依赖此VM。
- 基础insights不等于旧Dashboard全部指标；任务耗时包含排队，usage缺失不是0。工具历史从M4开始，不包含参数/输出，不回填历史。
- GitHub writer/governance仍关闭；M5规划见 [治理迁移](../../superpowers/plans/2026-11-16-m5-governance.md)。旧版真实写入与云端只读联调保持原证据边界；P3冻结语义未通过，不因架构迁移改变。

运行入口：[M4部署](../../../deploy/m4/README.md)。本次只证明隔离虚拟机上的定向工程行为，不是生产HA或语义质量验收。
