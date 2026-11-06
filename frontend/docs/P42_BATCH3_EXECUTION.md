# P4.2 第三批审批与执行闭环

2026-11-06，执行用户“推进2”，对应既有计划第三批审批和执行结果闭环。

## 实现范围

审批中心统一使用授权项目，接入 execution_state 六种状态筛选、20 条分页和同条件 total。切筛选回到第一页，选择详情以 approval_id 绑定。详情复用完整固定快照，读取当前 version 后显式批准、拒绝和撤销，自审和过期展示原因。409 只刷新权威列表与详情，重新提交需要再次点击。

申请人开发者在审批详情及任务 ID 详情中读取 TaskView 和本人 ActionPreview，提供已批准 prepared 状态的恢复、发送前取消，以及 unknown/dispatching 状态的只读核对。取消解析 cancel_result/task envelope，核对按角色消费 TaskView/ActionPreview union。审批人读取他人的安全预览，核对后刷新预览，私有任务与事件读取边界保持由后端授权。

当前详情每 5 秒 GET，终态、离页和授权拒绝停止。身份、项目和对象切换会中止请求并屏蔽旧回调。操作处理中同步锁定按钮，写请求保持一次显式提交。HTTP 200 的失败结果展示业务失败及 reason_code，operation 账本成功可与 native PAUSED 并存，late_cancel 显示取消竞态和已验证 Issue。外链校验 http/https。

真实浏览器联调发现 BFF 误把零字节可读流当成非空请求，导致无请求体 resume 返回 400。新增反例复现后，代理按有界读取后的实际长度处理允许为空的 resume/DELETE，非空请求继续校验 JSON、Content-Type 和大小。

## 实施决定

- 沿用用户已授权的无 HEAD 工作区，既有目标文件和 hash 归档到 artifacts/p42-frontend-batch3/before 与 before-hashes.json。后补的 BFF 两文件原内容在工具读取记录中，首轮文件快照未包含它们。审计成本为缺少完整 Git 差异。
- 将计划第四批中的治理浏览器场景提前到本批验证，以核对执行控制是否能经真实 BFF 使用。任务列表、日期筛选和 URL 状态按第四批接续，成本为本批增加测试 host 和 5 个浏览器场景。
- 独立测试 host 使用临时数据库、Mock 模型、合成合法源报告及本机 httpx.MockTransport。原生审批、授权、claim、permit、operation 账本和恢复服务均复用正式后端。真实 GitHub 写入与付费模型调用均为 0。

## 红绿验证

基线为 27 文件、193 项通过。新增能力反例先失败，再接入 capability、审批/执行组件和真实服务。首轮目标 20 项通过。类型检查发现查询推导为 unknown，补充显式 ActionPreview/TaskView 泛型后通过。

零字节流反例先 1 失败、10 通过，修复后代理相关 16 项通过。本人仅 approver 角色核对时后端返回本人 TaskView，初版错误拒绝 union，补反例后改为重新 GET 审批预览。新增 5 秒轮询至终态停止的回归。首次 5 个浏览器场景有 2 个恢复被 BFF 拒绝，修复后 5 个通过。

## 当次门禁

| 命令，在 frontend 目录执行 | 已验证结果 | artifacts/p42-frontend-batch3 下证据 |
|---|---|---|
| pnpm test | 29 文件、212 passed | tests-final.log |
| pnpm lint | 通过 | lint-final.log |
| pnpm build | 通过 | build-final.log |
| pnpm typecheck | 通过 | typecheck-final.log |
| pnpm exec playwright test governance.spec.ts | 5 passed | e2e-second.log |
| pnpm exec playwright test | 25 passed，约 1.4 分钟 | e2e-final.log |

治理浏览器覆盖另一身份批准、申请人恢复、重复 resume 仍单次发送、审批人私有 GET 拒绝、拒绝/撤销零发送、真实取消 envelope、未知结果只读核对与 late_cancel。成功页面检查 1440px 和 390px，移动端断言无横向溢出。全量包括 5 个治理、5 个提案、4 个 MCP 及 11 个工作台场景，pageerror 断言全部通过。

开发服务器仍有既有 destination stream errored 日志，digest 4275876386。该日志原因尚未关闭，当前证据仅支持上述工程验证范围。

## 独立审查

一次只读独立审查发现三项 Important/P2，均通过具体组件反例复现并修复。

1. 审批列表拒权只清审批缓存，保留申请人已读 task/action。增加失败反例后，拒权现清理当前项目全部缓存。review-cache-red.log 为 1 失败、10 通过，相关回归修复后 17 项通过。
2. 治理子面板拒权后 TaskCenter 父层仍显示摘要、事件和结果。现将拒权传播到按用户/项目/任务绑定的父状态，隐藏旧结果并停止查询，显式重试重新核对权限。
3. 审批人的 late_cancel 预览没有取消竞态提示。固定快照现展示该提示及 Issue，申请人组合视图避免重复提示。

后两项回归先 2 失败、12 通过，再修复至 14 项通过，日志为 review-parent-late-red.log 和 review-parent-late-green.log。修复后全量单测 212 项及 lint/build/typecheck 通过，最终浏览器日志见上表。当前无延后的小项。

## 同步与剩余范围

接口需求统一记录在 [第三批共享同步](../../docs/P42_FRONTEND_BATCH3_SYNC.md)。当前治理联调均复用已交付接口。下一批为任务中心授权列表、组合筛选、时间区间、URL 恢复及对应浏览器验收。
