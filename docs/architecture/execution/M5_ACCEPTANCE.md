# M5 Java 治理与 writer 迁移验收

日期2026-11-16；基线 `ccbe72f66f02a9ac4629ca18ba9337c40e7f634a`（M4），开发分支 `feat/java-control-plane-python-engine`。本批交付后端治理能力，前端独立适配；真实GitHub写入未启用，本批没有新动作的人工审批证据。

## 实现

Java新增 `governance/{GovernanceStore,ActionSnapshot,ProposalService,ApprovalService,OperationService,OperationDispatcher,GovernanceController}` 与 `integration/github/{GitHubIssueWriter,GitHubIssueReconciler}`。MySQL V8/V9保存不可变动作、版本审批、一次许可/操作账本、脱敏审计及独立approved_hash。没有复制旧Agno审批表或把旧已批准动作转为新许可。

ANALYST/ADMIN根据自己的完成报告提案，ADMIN审批其他人的动作。预览包含完整目标、标题/正文、证据、风险、operation标记及hash；审批人不因此获得申请人完整报告/会话。Java复核source task/execution/artifact精确字节hash、原命令config版本、当前项目与撤销状态、引用资格；批准与派发均验证来源，消费时再检查独立审批hash。配置变化需要新分析/动作。

申请人/审批人凭据与membership、项目、源任务/报告、动作/审批/操作均在事务内验证。最终消费SQL再检查当前deadline和双方凭据有效期；许可消费、dispatch_count=1、DISPATCHING同事务提交。网络在事务之后，一次固定长度流式POST禁自动重试。201仍需GET全文/URL验证；断线、超时、消费后崩溃只读核对，找不到保持UNKNOWN。派发后取消保留late_cancel，不能声称撤回Issue。

自动调度在LIMIT之前筛选实例允许仓库并跳过有效claim，按ledger更新时间轮转核对，不让不允许仓库或旧UNKNOWN占满队列。默认writer与unlock均关闭；主部署Java为m5、Python沿用m4。前端能力governance/github_writer仍false，新增governance_backend=true表明后端接口可接。

## 验收口径

Java定向测试7项：快照/来源拒绝、敏感字段、中文换行与emoji跨语言hash、MySQL数值到期、远端完整对象匹配、丢POST响应不重发、201后GET与默认禁写。只运行这两类新测试，没有重复旧M1完整集或旧Python全量集。

真实服务矩阵运行 `tests/acceptance/m5_governance.py`，使用独立 `m5-*` tenant与合成报告，标记 `source_mode=controlled_governance_fixture`。报告直接由验收夹具准备，不冒充本批真实模型分析；应用请求仍通过Java认证、角色、来源/hash及事务。远端fixture使用持久HTTP请求计数库，无真实GitHub令牌，没有计费模型请求。

| 原P2场景名 | 新架构验证 |
|---|---|
| approval_wait | 提案落库后重启Java，同key返回原预览/hash，另一身份审批后一次POST |
| approved_before_dispatch | 批准落库后kill Java，另一实例推进，一次POST |
| post_response_lost | HTTP已持久创建后断开，UNKNOWN，另一实例GET核对成功，POST仍1 |
| after_remote_before_db | fixture持久创建后阻塞响应，kill正在调用的Java；账本DISPATCHING，另一实例claim到期后仅GET成功 |
| two_workers | 两Java并发推进同一动作，仅一个有效消费，POST=1 |
| late_cancel | UNKNOWN时取消，保留late_cancel；核对成功仍显示远端已发生 |
| unknown_hidden | 暂不可见时reconcile/resume仍UNKNOWN；恢复可见后成功，POST不增加 |
| no_write_pending/rejected/cancelled/revoked/expired/role_revoked | 六类禁止写入场景均0 POST |

原13场景对应的新矩阵核心期望7次POST、六类零写入、每operation最多1次；其后逐项重复推进仍不重发。这里的approved_before_dispatch是在批准后、消费前退出，没有声称执行任意指令级崩溃注入。

额外门禁覆盖source引用/仓库/execution拒绝、预览hash/版本/禁止自批、重复决定、config变化、默认writer禁写不消费、正文/报告/独立审批hash篡改拒绝、同名跨tenant和owner预览/审计隔离、行锁等待跨deadline零消费、自动调度跳过五个不允许仓库动作。

最终20组全部通过，tenant=`m5-33821bc5f2`。本次核心13场景POST总量7，额外自动调度1次；另有1条在默认禁写实例被拒绝且保留审批的动作，在最后重复推进时由已启用的fixture实例正常消费。因此全批共9次fixture POST、每个operation最多1次，新增篡改/过期/权限失效场景均0。三个临时fixture容器已移除，主Compose10服务运行、5个健康检查均healthy，默认writer仍禁写。Java定向package、Python验收脚本Ruff/格式、公共DTO Schema与样例校验、部署jar一致性及diff检查完成，细节见机器证据。

## 发现与修正

首次到期夹具暴露MySQL表达式返回Long而非Boolean，导致到期漏拦；改为兼容数值/布尔并通过到期门禁。随后一次独立静态审查指出两项Important，均以真实服务失败复现后修正：等待审批人凭据锁跨deadline时仍可消费；五个不允许仓库动作在LIMIT前堵住允许动作。前者将时效条件放入最终消费SQL，后者在SQL选择前筛选允许仓库并按ledger轮转。没有二次审查循环。

验收初始化曾因Docker共享网络命名空间的loopback端口映射及根夹具重启造成连接reset；修正fixture监听与统一生命周期后继续，未作为产品通过证据。失败日志保留在忽略目录，最终机器记录关联最终源码与产物hash。

## 限制与下一入口

- 本批是新Java治理fixture验收，不是再次真实GitHub写入。旧P2私有仓库人工审批写入/防重与旧云端模型只读联调保持各自历史证据；不能拿旧动作批准新版写入。
- 当前ADMIN兼作审批角色，仍是本地身份/项目角色体系，没有宣称企业双人SSO。前端完整预览、项目切换、UNKNOWN/late_cancel与角色拒绝仍由独立对话做浏览器门禁。
- POST消费后即使可能尚未发网络也不自动重发；代价是部分动作会长期UNKNOWN，需要人工核对。只读默认查最近100个Issue，支持显式Issue号核对，不保证历史远端完全可见或生产exactly-once。
- 分布式MySQL行锁/唯一消费在双实例fixture验证，单节点MySQL/RabbitMQ及同VM文件卷不构成HA。备份恢复禁写演练在M7；本批默认关闭writer/unlock，未开启真实凭据。
- P3冻结语义仍未通过；原108次合成运行/72次检索指标与本批无关。

完整结果见 [机器证据](evidence/M5_VERIFICATION.json)，部署见 [M5运行](../../../deploy/m5/README.md)，契约及前端交接见 [治理API](../M5_GOVERNANCE_API.md)。下一后端批次为 [M6计划](../../superpowers/plans/2026-11-16-m6-quota-webhook.md)。
