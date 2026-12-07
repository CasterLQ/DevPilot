# M4 前端第四批交付记录

更新于 2026-11-16。

## 已交付

- 审批中心接入 M5 原生治理动作账本，读取动作及待审批分页，展示完整固定快照、审批版本、操作状态和审计记录。
- 审批决定/撤销携带后端快照中的 `approval_id`、`expected_version` 与 `expected_hash`。申请人按 M5 状态执行继续、取消和只读核对；可选 Issue 编号只接受正整数。
- 工作台提案入口依据成功分析任务提交 `source_task_id`，请求使用稳定 Idempotency-Key；重复打开/刷新前先核对已有动作，操作结果写回真实动作列表。
- 新增 Token 配额页，读取租户/项目 UTC 日桶、计费或保留量、剩余量和 reservation 状态；未知调用保留语义来自 API。
- 新增仅管理员可访问的诊断页，展示任务、控制 Outbox、Webhook 投递统计、quota、engine 和 DLQ 覆盖。项目 DLQ 数量为 null 时显示未提供。
- 导航按 capability、项目角色和 ADMIN 权限门控；读取遇到授权拒绝后遮蔽缓存数据。Webhook secret/配置不暴露到浏览器。

## 验证

在 `frontend/` 执行：

| 检查 | 结果 |
|---|---|
| `pnpm exec vitest run tests/m5-m6-contracts.test.ts tests/identity.test.ts` | 2 文件、6 项通过 |
| `pnpm lint` | 通过 |
| `pnpm typecheck` | 通过 |
| `pnpm build` | 通过，生成 `/approvals`、`/quota`、`/diagnostics` 路由 |

早期 typecheck 曾与 Next 路由类型生成并发，读到旧 `.next/types`；生产 build 完成后串行重跑 typecheck 通过。无 VM 浏览器/API 联调，因此没有验证当前服务器实例的管理员授权、Redis会话或真实记录呈现。未运行整套过时组件回归；本批行为以定向合同/identity 检查和构建为证。

后端路径 ID 语义及无需新增 API 的边界记录于[前后端同步项](../../docs/architecture/M4_FRONTEND_BACKEND_SYNC.md)。
