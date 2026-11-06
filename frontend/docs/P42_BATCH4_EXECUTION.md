# P4.2 第四批任务中心

2026-11-06，按用户“推进3，测试无需太多”执行任务中心授权列表和详情。

## 实现

任务中心使用已交付 GET tasks，展示本人在授权项目内的任务摘要、生命周期、原生状态、创建时间和工作流。搜索、生命周期、工作流和创建时间按 AND 组合，20 条分页，空页保留同条件 total，允许上一页或返回有效页。

日期按本地时区输入，转换为 Unix 秒，包含起点、排除终点。前端提交前验证区间、长度及时间有效性，后端 422 保留输入并给修改入口。URL 保存 project、q、lifecycle、workflow_id、started_from、started_before、offset 和 task，刷新及浏览器导航可恢复。清除筛选同时清除未提交草稿和错误。

任务列表和详情分别读取 TaskSummary/TaskView，详情按权威字段显示业务结果、原生状态、原因、持久事件和完整结果。工作台跳转使用服务器返回的 session_id。治理开发者复用第三批恢复、取消和核对，操作后刷新任务列表，其他工作流复用只读详情。

读取消耗 Query 中止信号，主体、项目和详情切换隔离旧请求，离页取消查询。任一相关读取遇到401/403/404即隐藏列表和详情并清理项目缓存。非终态详情每5秒 GET，终态或错误停止。列表409只补读一次相同条件，持续冲突给手动刷新入口。侧栏与页面内项目选择同步 URL，切项目重置 offset 和选中任务。

## 实施决定

- 沿用已有无 HEAD 工作区，原 TaskCenter、样式和组件测试快照及 hash 保存到 artifacts/p42-frontend-batch4。侧栏额外修改前另存快照与 hash。治理面板仅增加 tasks 查询失效，其前版可从第三批清单和读取记录核对。
- 按用户本轮要求缩减验证扩展，新增2项日期/URL检查、2项任务组件检查和2个浏览器场景。复用既有治理测试，当前批次不重复完整工作台/MCP/提案浏览器矩阵。成本为本批浏览器证据覆盖任务中心与治理相关路径。
- 复用既有合成历史夹具，仅在隔离测试 host 增加两个独立用户。浏览器连接真实后端+BFF，临时数据和 Mock 模型，合成历史用于确定分页和时间边界，真实 GitHub 写入与付费模型调用为0。

## 验证与修复

日期/URL模块缺失时测试先失败，接入后2项通过。新增任务组件流程先2失败、2通过，接入列表/筛选后6项定向检查通过。全套当前30文件、216项通过。

浏览器初次查询/恢复/会话跳转通过，切项目场景先遇到两个授权项目选择器的定位歧义，限定侧栏/主区域后继续。随后的真实反例发现侧栏切项目未同步 tasks URL，旧 URL 将项目切回，补同步后两个浏览器场景通过。

一次独立只读审查未发现 Critical/Important 问题，发现清除筛选保留未提交草稿的 Minor。该问题影响按钮的直接作用，扩充现有组件场景复现为1失败、3通过，重置草稿和错误后6项定向检查通过，测试场景数量保持不变。无延后审查项。

## 当次门禁

完整日志在 artifacts/p42-frontend-batch4。

| 命令，在 frontend 目录执行 | 当前结果 | 日志 |
|---|---|---|
| pnpm exec vitest run tests/task-center.test.tsx tests/task-filters.test.ts | 6 passed，含2项既有检查 | tests-focused-final.log |
| pnpm test | 30文件、216 passed | tests-final.log |
| pnpm lint | 通过 | lint-final.log |
| pnpm build | 通过 | build-final.log |
| pnpm typecheck | 通过 | typecheck-final.log |
| pnpm exec playwright test tasks.spec.ts | 2 passed | e2e-tasks-final.log |
| pnpm exec playwright test tasks.spec.ts governance.spec.ts | 7 passed，33.5秒，pageerror断言通过 | e2e-final.log |

1440px和390px截图已检查，移动端无横向溢出。新流程验证了浏览器前进/后退和刷新恢复。新增检查共4项，其他检查复用既有范围，完整工作台/MCP/提案浏览器矩阵本批未重跑，原25项证据保留在第三批记录。

开发服务器仍出现既有 destination stream errored 日志，原因尚未关闭，当前浏览器 pageerror 断言通过。

## 同步

本批复用既有接口，目前无必需新增后端适配项。进度和后续接口问题统一记录在 [第四批共享同步](../../docs/P42_FRONTEND_BATCH4_SYNC.md)。当前浏览器工程证据不包含真实模型语义质量或生产部署验收。
