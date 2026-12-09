# Quota v1

Java服务认证内部接口reserve/settle请求与返回Schema保存在v1。reserve.command还必须通过既有 `contracts/v1/analysis-requested.schema.json`、持久命令及在线授权，不能以外层Schema代替完整命令/lease校验。服务端从已保存命令预算推导reserved_tokens。

call_id绑定execution/generation/worker/lease_epoch与原请求hash。UNKNOWN不退款，后到已知usage可结算；SETTLED的不同结果冲突。公共配额、Webhook与诊断口径见 [M6契约](../../docs/architecture/M6_QUOTA_WEBHOOK_API.md)。Webhook无新增MQ schema，任务复用analysis.requested.v1。
