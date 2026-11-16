# M1 验收

2026-11-16完成Task2–4。交付Java业务控制面、Python服务骨架、独立MySQL/Redis/RabbitMQ基础设施及契约。

## 已实现

- 本地访问令牌摘要认证、Redis会话、CSRF、租户/项目角色和每次请求撤权检查。
- 任务、首attempt、授权引用、Outbox和审计在同一MySQL事务写入。幂等域包含tenant/requester/project/key，202回执保留原始快照。
- MySQL行锁定义受理与撤权顺序，跨租户同名用户/项目、外部session均被拒绝。当前任务读取限申请人及有效项目成员身份。
- Outbox逐条claim、30秒租约、publisher confirms与mandatory returns，网络等待位于数据库事务外。失败10秒后可再投，同一message_id和字节保持不变。
- RabbitMQ持久命令/事件队列、10秒延迟重试入口、DLQ和分离发布/读取权限。运行账户禁止修改拓扑。
- 三份Flyway迁移，引擎schema版本初始化，两个服务的liveness/readiness，离线wheel与固定digest容器构建。

## 实测

| 检查 | 结果 |
|---|---|
| Java真实依赖精简集成 | 8项通过，0失败/错误/跳过，12.69秒 |
| 跨语言契约 | 97个共享案例，Python101通过、Java102通过 |
| Linux容器 | 5个新服务健康，真实空库启动和全容器重建通过 |
| 重建持久化 | 先提交PENDING Outbox，重建后发布SENT，任务和202回执保持一致 |
| Redis故障 | 认证503、readiness503、liveness200，恢复后健康 |
| 原有容器 | 原9个运行容器ID核对一致 |

核心场景组合覆盖并发幂等、改内容409、越权/伪造身份、session作用域、角色撤销、Redis Cookie/CSRF、账户跨库/DDL拒绝、事务回滚、发布确认、过期claim重投及不可路由保留。

独立审查发现1项Important。最大16384个四字节字符合法输入写入TEXT时超过65535字节。先复现503失败，再追加V3迁移为MEDIUMTEXT，最大输入受理和完整8项测试通过。未修改已应用V1迁移。未发现其他阻断项。

Task2暂缓的超长整数分类已在本批统一为最多1000个十进制数字，超限INVALID_JSON，新增正负边界案例。原Task2验收保留当时93个案例的历史计数。

## 实施取舍与后续

按快速推进要求，将计划中的分文件测试合并为一个真实依赖测试类，围绕关键故障和权限路径组合验证。同一用户的提交先锁凭据和项目成员行，初版会串行化该用户的并发受理。后续吞吐优化需保持撤权与幂等事务语义。

拓扑由bootstrap单点生成和导入，Java只引用固定名称。实际部署Java镜像为Temurin21.0.13+9，本机编译和集成使用JDK21.0.11。均在Java21范围内，基础镜像已锁digest。

RabbitMQ为单节点。消费者有限重试计数、Python持久接管、结果去重及SSE属于M2。当前引擎骨架初始化schema版本并检查依赖，真实Agno/Memory/Context迁移接续M3。浏览器BFF接续M4，审批写入接续M5。

部署入口和命令见[虚拟机部署](../../../deploy/m1/README.md)，脱敏计数、源码/产物hash见[验证证据](evidence/M1_VERIFICATION.json)。
