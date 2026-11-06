# 总览与单任务观测执行记录

2026-11-06，用户授权第五项，依据 [实施计划](superpowers/plans/2026-11-06-insights-frontend.md) 对接现有查询能力，并记录完整聚合的后端缺口。

## 当前交付

Dashboard替换旧占位总览，复用授权TaskPage的total与8条最近任务。完成态、失败态、执行中分别按lifecycle查询，支持近24小时、7天、30天和全部创建时间。可见pending审批独立使用当前项目、全时段授权范围。最多5次GET，界面说明分别读取和本地读取完成时间，失败/未知显示未取得值，缺权限显示无读取权限。

Observability替换聚合占位，提供授权任务列表/搜索/分页、URL任务恢复、手动ID、真实TaskView和既有TaskInspector。活动详情每5秒GET，终态/失败停止，来源、usage、attempt、actor和执行摘要沿用既有安全输出。切主体、角色、项目及详情中止旧读取，拒权清理并保持遮蔽至重查成功。侧栏切项目同步观测URL。

事件摘要按event_id去重，只计tool/model终态。角色执行次数与provider请求次数分开表达，每条角色耗时独立展示。usage.total_tokens只接受非负安全整数，有真实0时显示0，缺字段或没有采集时为null并显示未采集。estimated_tokens不作为上报Token；Token字段覆盖率的分母为当前返回的角色终态事件。

## 实施决定和范围

- 现有后端没有dashboard/metrics聚合路由，当前总览复用已交付查询，不扫描所有历史后在浏览器计算全局指标。各计数并非同一事务快照，界面明确说明，完整聚合通过共享契约请求后端适配。
- 第五项本批交付最小授权总览和单任务观测。跨任务趋势、原子统计快照和provider调用覆盖待后端交付。接口范围和验收建议见 [共享同步与适配请求](../../docs/INSIGHTS_FRONTEND_BACKEND_SYNC.md)。
- 复用身份、项目、资源边界和检查器，增加dashboard服务与trace-summary，不增加图表依赖或公开新管理API。
- 沿用无HEAD工作区，原页面、侧栏、样式和测试host快照及hash保存到artifacts/insights-frontend/before与before-hashes.json。前端与共享docs为本批修改范围。
- 按用户前轮要求新增检查保持精简，4项关键服务/组件检查、2个新浏览器场景，复用既有任务与治理回归。

## 验证与审查

新增服务/组件缺失时先失败，接入后4项通过。组件计数加载期已存在节点，测试调整为等待实际值。React纯度检查要求Date.now放入惰性state初始化，已修正。类型检查通过。

初次2个真实隔离后端+BFF浏览器场景通过，验证TaskPage total与总览43条计数一致、8条最近任务、跳转真实轨迹、缺usage、持久工具事件完成后的轮询、Sources、切项目及撤权。历史43条与受控完成任务均为明确合成夹具，模型配置Mock，真实GitHub写入及付费模型调用为0。

一次有界独立只读审查未发现Critical/Important或新增Minor，无待修复审查项。

## 当次门禁

证据目录为artifacts/insights-frontend。

| 命令，在frontend执行 | 当前结果 | 日志 |
|---|---|---|
| pnpm exec vitest run tests/insights.test.ts tests/insights-pages.test.tsx | 4 passed | green-pages.log |
| pnpm test | 34文件、228 passed | tests-final.log |
| pnpm lint | 通过 | lint-final.log |
| pnpm build | 通过 | build-final.log |
| pnpm typecheck | 通过 | typecheck-final.log |
| pnpm exec playwright test insights.spec.ts | 2 passed，22.3秒 | e2e-initial.log |
| pnpm exec playwright test insights.spec.ts tasks.spec.ts governance.spec.ts | 9 passed，41.8秒，pageerror检查通过 | e2e-final.log |

本批新增4项关键检查和2个浏览器场景，其他任务/治理场景复用既有回归。原有资源、MCP和完整工作台矩阵沿用对应批次证据，本轮没有重复整个浏览器矩阵。

## 已知限制与接续

界面检查1440/768/390/320布局，其中总览和Trace分别保存桌面/移动截图。指标口径限当前真实接口能力，完整B4/B7聚合验收待后端适配。单机部署与恢复、完整生产身份方案及真实模型质量继续按相应阶段交付。

前期destination stream开发日志的根因尚未定位，本批9场景最终日志未复现该条错误。Shell页脚改为说明当前授权数据范围。
