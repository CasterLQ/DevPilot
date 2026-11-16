# DevPilot M0 兼容性探针

此目录是可删除的预检工程，不是控制面或执行面产品脚手架。不会调用真实LLM、不会创建GitHub Issue。

| 文件 | 验证边界 |
|---|---|
| `test_agno_mysql_probe.py` | Agno session/run/memory、独立进程读取、更新删除、跨库账号拒绝、JSON快照事务、失败传播、无模型Workflow持久化 |
| `test_index_generation_probe.py` | 真实embedding/LanceDB、新版本构建、失败保留旧版、旧版可读、两个独立读进程屏障 |
| `test_bootstrap_probe.py` | 私有配置生成可重复运行、不轮换已有凭据；Linux下收紧已存在宽权限目录 |
| `java/` | Spring Boot4.1.2 + Java21 的JDBC/Flyway/Security/Redis Session/AMQP/Testcontainers真实集成 |
| `infra/` | 仅M0使用的隔离Compose、凭据初始化和Linux运行入口 |

运行前阅读 [环境要求](../acceptance/environment-requirements.md)，结果见 [M0验收](../../docs/architecture/execution/M0_ACCEPTANCE.md)。

已知边界：索引并发读取直接使用不可变generation的LanceDb适配器，没有移植完整ProjectKnowledge策略；SQL快照测试没有移植ContextManager；Java测试没有实现业务RBAC或任务状态机。只有后续对应阶段的回归才能证明完整能力迁移。
