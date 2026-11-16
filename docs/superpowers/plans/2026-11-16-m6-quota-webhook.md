# M6 配额、Webhook与诊断计划

2026-11-16。本文件仅规划，M5本轮不启动M6。前置 [M5验收](../../architecture/execution/M5_ACCEPTANCE.md)，前端继续独立接入M4/M5产品门禁。

## 配额预留与结算

定向扩展Java `quota/`、Python `runtime/guard.py` 及现有model_call记录，新增独立迁移与版本化内部契约。MySQL保存租户/项目限额与预留/结算事实，Redis辅助快速计数；provider调用前在执行租约/generation范围预留，完成后按可用usage结算。缺失usage保留unknown/估算口径，不能视作0或自动解除预留；失败、过期lease、重复回报与Redis故障需有明确策略。保留当前每任务调用上限及上下文边界预算。

## GitHub Webhook

新增Java `integration/github/webhook/`：原始bytes验签（常量时间比较）、最大body、event/action白名单、X-GitHub-Delivery幂等、受信任installation/repository→tenant/project映射。入库任务与Outbox同事务，不让payload指定凭据/任意仓库/用户；本系统operation标记与机器人事件回环按明确规则忽略。Webhook触发只读分析，不自动审批writer。

## 故障门禁与运维入口

覆盖重复投递/并发、签名错/body被改、未知event/action/仓库、回环、预算不足、预留后崩溃、usage缺失与重复结算、Redis失效和旧worker迟到。沿用隔离VM服务与确定性provider/HTTP夹具，不默认新增计费模型请求。补租约/Outbox/DLQ的受授权诊断查询和操作说明，不建立通用监控平台。

完成Java/Python定向测试、部署验证、M6_ACCEPTANCE与前端契约后再规划M7空环境/备份恢复/双实例/真实只读专项；真实模型或GitHub写入使用当次具体授权，M5未知操作不得重置为可重发。
