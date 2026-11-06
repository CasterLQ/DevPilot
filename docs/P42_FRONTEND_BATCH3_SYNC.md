# P4.2 前端第三批同步

2026-11-06，前端审批与执行结果闭环已接既有 P4.2 治理接口。

## 已同步

- GET approvals 消费 execution_state、limit、offset 和授权 total。详情按 approval_id，决定和撤销带当前 expected_version，409 重读后由用户再次确认操作。
- 申请人使用 TaskView 和本人 ActionPreview 控制 resume/cancel/reconcile，未知发送结果仅开放只读核对。审批人核对消费安全预览，额外私有任务和事件 GET 有浏览器拒绝证据。
- BFF 修复浏览器零字节流的 bodyless resume，后端请求契约继续复用。
- 隔离测试 host 中使用真实原生治理、claim/permit/operation 账本和恢复服务，本机 HTTP transport 模拟 GitHub，记录实际测试发送次数。

## 后端适配项

本批暂无必需新增接口或业务适配。后端生产源码和数据保持本批交付边界之外。提案源任务过滤的可选建议沿用 [第二批同步](P42_FRONTEND_BATCH2_SYNC.md)。后续具体接口异常继续补在本文件。

## 证据和接续

当次测试、真实联调边界及发现的问题见 [前端第三批记录](../frontend/docs/P42_BATCH3_EXECUTION.md)。前端下一批推进任务中心列表、筛选分页、日期和 URL 状态。本批治理证据使用合成报告与 Mock 模型，真实外部写入为 0。正式部署和真实模型质量验收按各自阶段记录。
