# M5 Java 治理与 GitHub writer 迁移计划

2026-11-16。本文件仅下一批规划，M4本轮不启动writer。前置：[M4后端验收](../../architecture/execution/M4_ACCEPTANCE.md) 与独立前端M4产品门禁。禁止把旧P2已通过视作新架构已通过。

## 1. 动作快照与审批权威

定向迁移旧 `backend/src/devpilot/governance/{contracts,approvals,store,execution,recovery}.py` 和P2验收矩阵。Java新增 `governance/{ProposalService,ApprovalService,OperationService,OperationRepository}.java` 及独立Flyway迁移；Python不再持有业务审批事实。

输入绑定可见任务、报告artifact/hash、来源及项目配置版本；草案形成不可变预览/有效期/摘要。创建后修改内容必须新建动作。MySQL状态及条件更新保证审批、权限复核和版本一致性；禁止自批，另一具备角色的身份决定，显式记录人工决定。授权撤销、来源失效、取消、到期都要在派发前生效。

输出版本化proposal/decision/operation DTO及Java API契约。UI继续由独立前端接入，未接通时能力保持false。

## 2. 一次派发与外部不确定结果

新增 `governance/{DispatchPermitService,OperationDispatcher,ReconciliationService}.java` 和 `integration/github/{GitHubIssueWriter,GitHubIssueReconciler}.java`。固定GitHub主机/仓库与受控载荷，写凭据只在Java。

许可复核、消费、操作账本进入DISPATCHING在同一数据库事务。唯一键/事务条件更新是持久防重依据，Redis锁只辅助并发；锁本身不能证明外部exactly-once。POST不自动重试，超时或崩溃窗口进入UNKNOWN，仅只读核对，暂不可见不能当作未创建再POST。恢复和两个dispatcher均不得再次消费同一许可。

## 3. 门禁与交付

- 复建P2原13场景：不可变预览、禁止自批、撤权/取消/到期、版本变化、重复审批、账本/重启恢复、发送前/发送后崩溃、UNKNOWN只读核对；增加Java双dispatcher竞争与跨服务报告绑定负例。优先复用fixture，不重复无关全量测试。
- 先用确定性GitHub夹具验证，不消耗模型。真实私有测试仓库写入需要新动作、明确预览及当次人工审批，不能沿用旧审批或把离线记录当人工签字。
- Java构建、定向测试、VM部署、M5_ACCEPTANCE/机器证据/前端契约更新并提交。只有新writer门禁通过后才开放对应能力；M6配额/Webhook另批推进。

实现前根据届时M4前端记录核对门禁；不提前承诺外部零重复或生产HA。
