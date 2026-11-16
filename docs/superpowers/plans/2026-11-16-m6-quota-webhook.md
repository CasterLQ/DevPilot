# M6 配额、Webhook与诊断计划

2026-11-16。本文件后端实施项已完成，见 [M6验收](../../architecture/execution/M6_ACCEPTANCE.md)。前置 [M5验收](../../architecture/execution/M5_ACCEPTANCE.md)，前端继续独立接入M4–M6产品门禁。

## 配额预留与结算

定向扩展Java `quota/`、Python `runtime/guard.py` 及现有model_call记录，新增独立迁移与版本化内部契约。MySQL保存租户/项目限额与预留/结算事实，Redis辅助快速计数；provider调用前在执行租约/generation范围预留，完成后按可用usage结算。缺失usage保留unknown/估算口径，不能视作0或自动解除预留；失败、过期lease、重复回报与Redis故障需有明确策略。保留当前每任务调用上限及上下文边界预算。

## GitHub Webhook

新增Java `integration/github/webhook/`：原始bytes验签（常量时间比较）、最大body、event/action白名单、X-GitHub-Delivery幂等、受信任installation/repository→tenant/project映射。入库任务与Outbox同事务，不让payload指定凭据/任意仓库/用户；本系统operation标记与机器人事件回环按明确规则忽略。Webhook触发只读分析，不自动审批writer。

## 故障门禁与运维入口

覆盖重复投递/并发、签名错/body被改、未知event/action/仓库、回环、预算不足、预留后崩溃、usage缺失与重复结算、Redis失效和旧worker迟到。沿用隔离VM服务与确定性provider/HTTP夹具，不默认新增计费模型请求。补租约/Outbox/DLQ的受授权诊断查询和操作说明，不建立通用监控平台。

完成Java/Python定向测试、部署验证、M6_ACCEPTANCE与前端契约后再规划M7空环境/备份恢复/双实例/真实只读专项；真实模型或GitHub写入使用当次具体授权，M5未知操作不得重置为可重发。

## 执行细化（用户开始M6）

沿用 `8929a0e` 新架构分支原位执行，前端保持独立对话。实现裁定：首批额度是UTC自然日输入+输出Token额度，默认tenant1000万/project100万；单次以配置context_budget+output_budget预留，实际usage可用才结算退款或追加，超额记录真实值并拒绝后续准入。UNKNOWN不自动过期退款。Redis失败停止新预留，已发出调用的返回先存引擎库再重试结算；Redis缓存从锁住的MySQL事实重建，不信任缓存丢失后的0。

- [x] Task 1：Java `quota/QuotaService,QuotaController`、V10迁移；Python `runtime/quota.py`、V5迁移和guard/reaper接入。扩展现有服务认证与lease内部查询，保留generation/worker/epoch绑定及现有单任务调用上限。并发余额、重复预留/结算、usage缺失/超预留、Redis不可用/丢缓存、旧lease、调用后结算恢复门禁通过。
- [x] Task 2：Java `integration/github/webhook/{WebhookVerifier,WebhookService,WebhookController}`和可信映射/投递表。原始bytes验签、事件/映射/回环与同事务准入完成；补齐共享repository_ref仅此字段支持owner/repo，双端契约及完整Webhook→Agno离线链路通过。
- [x] Task 3：Java `ops/DiagnosticsController`、引擎作用域诊断、`deploy/m6/diagnose.py`只读Rabbit总量；13组真实服务门禁、2项新增Java测试、Python105/Java106契约、部署、验收与前端契约/M7计划完成。

Webhook默认关闭，secret只在Java私有env；绑定installation/repository ID到tenant/project/现有service actor credential。没有项目级可信DLQ归属数据时API返回unknown，不把全局总量伪装成项目总量。模型与仓库使用明确mock，M5真实writer保持关闭。

一次独立只读审查未发现Critical/Important；预留超时但Java无记录时可能持续404的PENDING清理作为已说明的次要运维限制保留，未加入自动退款或清理。实际结果与成本边界以M6验收记录为准。
