> 2026-11-05当前前端任务由独立对话负责。P4.2后端已交付任务筛选与审批授权分页，已有治理接口与浏览器接续步骤见 [P4.2共同契约](P42_BACKEND_FRONTEND_CONTRACT.md)。P4.2整体验收待前端B3/B4核心闭环，后端当前121项相关回归通过。下文保留此前阶段交接。

# 前端下一批任务交接：B1 已完成，下一步 B2

2026-11-05 更新：B2 已推进既有 API 可支持部分，自动重连、URL任务恢复、当前页多轮与真实 Inspector/Markdown 已实现；63项前端测试与6个隔离后端+BFF浏览器场景通过。完整服务器会话历史仍缺 API，B2/F0 未整体验收。下一步先落实 [历史 API 请求](B2_HISTORY_API_REQUEST.md)，再验证列表/详情/分页/刷新多轮。当前成果与范围见 [B2 执行记录](../frontend/docs/B2_EXECUTION.md)。

更新：2026-11-04。本文可直接交给另一个前端开发对话。后端已完成 P3.0 评估基准冻结；这批没有修改业务 API，前端无需等待 P3 模型质量评估完成。

## 已确认的当前状态

- 后端 P2.0–P2.6 当前范围验收已通过，审批、治理恢复/取消/核对、持久事件和权限已有真实实现。详见 [后端 P2 验收](../backend/docs/P2_ACCEPTANCE.md)。
- 前端已有 Next.js＋BFF、业务令牌登录、`/devpilot/me`、POST SSE、按任务 ID 查询、Last-Event-ID 手动补流、审批决定和部分记忆 CRUD；F0–F3 没有整体验收。[实施状态](../frontend/docs/IMPLEMENTATION_STATUS.md)为前端状态源。
- B1 已完成：TaskView/ActionPreview/CancelResponse/reconcile union 和 Zod 运行时校验已接入；身份/项目作用域、登出缓存清理、统一 401、状态/事件适配及 BFF 请求限制和错误脱敏已实现。
- 本轮前端验证：Vitest 8 文件 / 30 项通过，typecheck、lint、Next.js build 通过。没有执行 Playwright 或真实后端浏览器联调；退出清 Cookie 不代表后端业务令牌撤销。不要从零重复初始化 Next.js 或重写后端治理服务。

## 第一批 B1：P2 契约、身份与状态适配（已完成）

| 任务 | 具体要求 | 主要位置 |
|---|---|---|
| 类型与运行时校验 | 分开 TaskView、ActionPreview、CancelResponse 和 reconcile union；保留未知字段/未知状态的安全降级 | `frontend/src/types/api.ts`、schema 与服务层 |
| 正确表达状态 | waiting_approval、recovering、cancel_requested、reconciliation_required 都不是业务成功；native PAUSED 不覆盖核对后的业务成功；late_cancel 可与成功并存 | 统一 task-state 适配器及工作台/审批/任务页 |
| 修正取消与核对返回 | cancel 解析 envelope；reconcile 可能返回申请人任务或审批人必要预览，不自动去读取他人私有 task | `frontend/src/services/tasks.ts`、approvals 服务 |
| 身份与项目状态 | 真实 `/me`；退出入口、统一 401；切身份/项目清理缓存并中止旧 stream，拒绝晚到响应污染界面；queryKey 包含身份与项目 | Shell、identity hook、Query/Zustand UI 状态 |
| SSE 类型 | `timestamp` 是 Unix 秒；保留 event_id、sequence、attempt、usage、source_refs、actor 摘要与 result；去重并正确处理旧 pause 后仍有新事件 | `services/events.ts`、task stream hook |
| BFF 失败边界 | Origin、代理白名单、body 大小/JSON、上游错误/超时；安全转发 X-Task-ID、Last-Event-ID、Retry-After；Location 只转同源；写请求不自动 retry | `frontend/src/app/api/*`、server policy |

B1 已覆盖真实契约适配、401/403/404/409、unknown、late_cancel、取消 envelope、项目切换/注销缓存清理，以及 BFF 无 Cookie/伪造 Origin/上游错误不泄漏 token/堆栈。完成 B1 不代表 F0 已验收。

## 第二批 B2：工作台持久历史与自动重连

B1 通过后，先推进已有接口可以支持的部分：

1. 拆分工作台的会话列表、消息区、Composer、Inspector；渲染真实 Agents/Tools/Sources/Context/Trace 数据，未知数据留空或标为暂不可用。
2. Markdown 禁用 raw HTML、过滤链接协议；依据任务类型和权限提供操作。
3. GET 事件流自动补读使用服务端 cursor/event_id；断线不重新 POST 分析。网络错误按既有计划 1/2/4/8/16 秒，最多 5 次；权限失效停止；用户主动断开不自动恢复。EOF 后 GET 权威状态，审批暂停/待核对不快速空转重连。
4. 活动任务由 URL 的 project/task 定位，刷新后恢复；多轮历史必须来自后端授权绑定，不能用 localStorage 伪造服务器历史。
5. Playwright 启动真实隔离后端＋BFF，用临时账号/SQLite/项目和明确 Mock 模型跑登录、两轮任务、刷新、断网重连及双用户拒绝。Mock 只算工程联调；真实只读模型联调另记录，GitHub 写入需要具体动作审批。

## B2/B4 的后端依赖：以下接口仍是拟新增

| 接口 | 前端用途 | 当前状态/约束 |
|---|---|---|
| GET `/devpilot/tasks` | 分页历史、筛选/搜索、工作台任务列表 | 拟新增；仅当前用户/项目授权绑定，稳定排序 |
| GET `/devpilot/sessions` | 会话列表 | 拟新增；按可访问任务聚合，不能暴露原生未绑定旧 session |
| GET `/devpilot/sessions/{id}` | 刷新/多轮会话详情 | 拟新增；只返回安全消息与结果，不返回原生完整 context/messages |
| GET `/devpilot/dashboard` | 真实状态汇总 | 拟新增；权限和统计覆盖范围必须明确 |

列表/会话适配器由后端另行排期，不属于 P3.0。前端可先完成 UI/service 的测试和待对接状态，但不得把 Mock 数据放进产品路径或将计划接口称为可用。需要接口时在根 docs 记录请求/返回、权限、排序/分页与验收条件；对照源码确认已有等价实现后再提新增请求。

这批前端对话的默认修改边界为 `frontend/` 和根 `docs/`。如确需实现以上 Python 适配器，先在共享 docs 明确接口与文件所有权，再协调后端开发，避免两个对话同时修改 `api.py/main.py` 或工作流。`backend/evals/`、P3 评分协议/冻结数据和生产 Agent 策略由本后端对话维护。

## B3 及后续顺序

B2 工作台通过 F0 浏览器验收后，再做 B3：分析结果→带幂等键提案→完整预览→另一身份批准/拒绝→申请人/worker 恢复→只读核对/结果。unknown 不重发写请求，审批人不能读取申请人的完整历史/私有 trace。B4 再做任务列表和 Dashboard；B5/B6 资源管理，B7/B8 观测/部署按原计划推进，不一次性把所有页面标为完成。

## 交给新前端对话的可复制任务

> 阅读 `docs/FRONTEND_NEXT_HANDOFF.md`、`frontend/docs/IMPLEMENTATION_STATUS.md`、`frontend/docs/API_INTEGRATION.md` 和 `frontend/docs/superpowers/plans/2026-11-04-frontend-p2-integration.md`。B1 已完成，推进 B2：会话历史、刷新恢复、自动 SSE 重连、真实事件 Inspector 和隔离后端浏览器验收。保留当前 Next.js＋BFF 架构，复用 P2 后端，不重写 writer/worker/审批运行时。缺失的 tasks/sessions/dashboard 接口先核查并在根 docs 提出清晰契约请求、协调后端；不可用 Mock 代替产品数据。前端业务修改限定 frontend；共享信息写 root/docs，不改 backend/evals 或 P3 基准。每批保存测试和实际联调证据，完成后更新前端实施状态及跨端同步文档。不要把工程测试称为浏览器/真实模型/生产验收。

参考：[API 对接说明](../frontend/docs/API_INTEGRATION.md)、[B1–B8 详细计划](../frontend/docs/superpowers/plans/2026-11-04-frontend-p2-integration.md)、[前后端同步状态](FRONTEND_BACKEND_SYNC.md)。
