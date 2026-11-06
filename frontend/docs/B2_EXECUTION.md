> 2026-11-05 P4.1接续验收已完成，B2/F0工作台工程闭环通过。最终71项前端测试、11个隔离真实后端+BFF浏览器场景及lint/build/typecheck通过。当前结果见 [P41_EXECUTION](P41_EXECUTION.md)，下文为此前B2部分完成时的记录。

# B2 执行记录

计划：`frontend/docs/superpowers/plans/2026-11-04-frontend-p2-integration.md`。开始：2026-11-05。

基线：B1 的 Vitest 8 文件 / 30 项通过。当前分支 feature/p1-memory，Git 无 HEAD，文件全部未跟踪。

Ruling: 沿用当前目录，不创建 worktree 或初始提交 — 仓库无可检出的提交，保留当前前后端开发成果 — 无 Git diff 基线，须以文件所有权和验证记录审查。

Ruling: 本批仅修改 frontend/ 和共享 docs/，历史 API 依赖提出契约请求 — 最新 FRONTEND_NEXT_HANDOFF 明确后端另行排期，未发现等价 API — 本批不能宣称持久会话列表/完整历史或 F0 整体验收完成。

Pre-flight: 任务流使用现有 POST tasks、GET task、GET events；列表/会话详情调用计划接口时必须明确 404/缺失能力；所有 keys 与回调按用户/项目/运行隔离。禁止自动重发 POST。

实施项：
- [x] 流读取、去重排序、限次重连、游标与权限错误测试及实现。
- [x] 工作台拆分、URL 恢复、手动补读、多轮绑定、真实 Inspector、安全 Markdown/导出。
- [x] 历史接口契约请求及 UI/service 待对接状态。
- [x] 真实隔离后端 + BFF 浏览器验证、最终独立审查及修正。

## 实现与证据

自动补读仅 GET events，指数退避1/2/4/8/16秒，最多5次重试，429遵守 Retry-After。EOF 后 GET 权威任务视图，按服务端 cursor 更新读取位置；pause 历史事件不提前停止，未知/暂停/等待审批/取消待处理/待核对不空转重连。用户断开、切项目、换任务或离页会中止旧读取。初次 POST 丢响应且无 task_id 时不自动重发；拿到绑定 ID 后仅走 GET 恢复。最后一次状态 GET 网络失败也可 GET 恢复。

工作台由 SessionList、ChatThread、TaskComposer、TaskInspector 组成，Inspector 展示后端返回的 Plan/Agents/Tools/Sources/Context/Trace。Markdown 不启用 raw HTML，拦截不安全链接、禁用远程图片加载，代码高亮/复制与报告 Markdown 导出可用。当前页续聊使用真实 session_id；URL `project`/`task` 刷新会查询已授权持久任务，读取不到的原始提问不补造。

历史列表/详情的 service/schema/UI 已按[共享契约请求](../../docs/B2_HISTORY_API_REQUEST.md)准备，但真实后端尚无 API，页面显示暂不可用，不缓存或生成假历史。后端实现后仍需联调/权限/分页与多轮历史浏览器验收。

## 发现与修正

- 登录表单原生 URL 编码与 BFF multipart 限制不兼容：失败路由测试复现后支持两种表单格式，保留4KiB限额。
- 内部 request host 与公网 origin 不一致导致登录跳转丢 Cookie：失败路由测试复现后使用 APP_ORIGIN 生成跳转地址。
- React StrictMode 重放 effect 中止 URL 恢复但未重新读取：失败组件测试复现后修正恢复生命周期。
- 独立审查的3项 Important 均已修正并验证 RED→GREEN：跨会话恢复不混入旧 turns；返回无 task URL 清空并停止旧运行；历史查询撤权清空缓存并禁用旧内容。无待延期 Minor。
- 最终浏览器日志发现首屏身份缓存差异导致 hydration mismatch：新增真实 SSR/hydrate 回归测试并以稳定首屏修正；E2E 已断言无 pageerror。

## 验证记录

2026-11-05：

| 命令 | 实际结果 | 证据 |
|---|---|---|
| pnpm test | 16文件 / 63通过 | `artifacts/b2-unit-final.log` |
| pnpm lint | 通过 | `artifacts/b2-lint-final.log` |
| pnpm test:e2e -- workspace.spec.ts | 6通过 | `artifacts/b2-e2e-final.log`、`frontend/test-results/b2-results.json` |
| pnpm build | 通过 | `artifacts/b2-build-final.log` |
| pnpm typecheck（build后串行） | 通过 | `artifacts/b2-typecheck-final.log` |

浏览器使用 Chromium、真实 Next BFF 与真实 DevPilot app、临时用户/双项目/SQLite/向量库。模型明确为 Mock；知识场景实际运行本地检索/Agent 路由。断线场景使用仅在 e2e/support/backend.py 中注册的已标记持久事件夹具与浏览器 GET 网络故障注入，不代表在线模型/外部副作用验收。测试没有修改生产后端源码、用户数据库或 `.env`；临时测试凭据在 teardown 删除。

覆盖登录→两轮→同一 session_id→浏览器返回→单任务刷新恢复、真实检索 Inspector、跨用户拒绝、GET 重连且零创建 POST、中断/切项目、390px无横向溢出、撤销令牌后重登。截图见 `frontend/test-results/workspace-{desktop,analysis,mobile}.png`。

B2 当前为部分完成。未进行真实付费模型/真实 GitHub 写入、后端新历史 API 或生产部署验收；完整服务器会话历史和 F0 门禁仍待后端 API 接续。未提交/推送。


## P4.1 持久历史接续

已接入P4.0会话查询，完成两轮任务→刷新→历史选择→session-only继续第三轮→再次刷新→重新登录恢复。会话搜索/分页、22轮详情及null原始输入通过真实HTTP和浏览器验证。task/session作用域、三个读取入口的撤权传播、迟到POST回调均有本地回归。SSE断线重连继续仅GET，主动断流夹具改为显式结束。

本次B2/F0工程范围验收通过，依据 [P4.1最终记录](P41_EXECUTION.md)。当前前端测试71 passed、Chromium E2E 11 passed，付费模型调用0、GitHub写入0。工程联调使用Mock和受控持久记录，真实模型语义质量由P3冻结报告管理，当前P3未通过。后续接续P4.2/B3治理与任务管理。
