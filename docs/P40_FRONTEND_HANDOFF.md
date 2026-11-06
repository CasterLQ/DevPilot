# P4.0 后端交付与 P4.1 前端接续

2026-11-05。**本交接已执行，P4.1及B2/F0工作台工程验收通过**。71项前端测试、11个隔离后端+BFF浏览器场景及lint/build/typecheck通过，详见 [P4.1执行记录](../frontend/docs/P41_EXECUTION.md)。下文保留P4.0交付与验收方法，下一批从 [P4入口](P4_NEXT_HANDOFF.md) 接续P4.2。P3冻结质量状态为未通过。

先读 [正式接口契约](B2_HISTORY_API_REQUEST.md)，使用既有 `frontend/src/services/history.ts`、BFF、运行时 schema 和工作台组件；无需重新初始化或重写后端。

| API | 接入方式 |
|---|---|
| GET `/devpilot/tasks` | 当前主体/项目任务列表；started_at DESC、task_id DESC |
| GET `/devpilot/sessions` | 当前主体/项目会话列表；updated_at DESC、session_id DESC |
| GET `/devpilot/sessions/{session_id}` | `{task:TaskView,user_message:string|null}` 轮次页；started_at ASC、task_id ASC |

都必填 project_id，limit 默认 20（1–100），offset≥0；两个列表支持 q（最多 200 字符）。客户端不要传 user_id。会话 ID 使用接口原样返回值，与 TaskView 一致，不用客户端标题或旧 session 别名替代。

响应完整样例在 [隔离 HTTP 证据](../artifacts/p40-api-evidence.json) 的 responses，下含三个实际响应；[OpenAPI 摘录](../artifacts/p40-openapi.json) 仅保留这三个 GET，完整 schema 读取运行后端的 `/openapi.json`。样例身份与消息均为合成测试数据，持久库已删除，不可拿样例 ID 请求开发者现有数据库。

## 建议本次前端验收流程

1. 启动隔离临时后端+真实 BFF，以合成开发者账号登录，明确使用 Mock/纯偏好工作流，创建同一服务器 session 的两轮任务。
2. 刷新浏览器，从服务器列表选回该会话，读取详情完整轮次；确认两条原始输入、对应结果和 TaskView 权威状态一致。
3. 在该会话继续第三轮，再次刷新核对任务数和内容；limit=1 验证列表和详情分页，查询为空显示空状态。
4. 用另一个账号或项目访问原会话，应为 404；退出/切换主体清理查询缓存、停止旧 SSE，避免旧响应污染当前界面。撤销令牌/角色后停止查询与重连。
5. user_message=null 显示原始输入暂不可用；summary 可能是 task_id；不要由摘要、其他任务或本地缓存补出虚构用户消息。409 表示绑定变化，重新 GET 安全查询，不重新 POST 原业务任务。
6. 保留单任务 URL 恢复、SSE event_id 补读和最终 GET 权威状态行为。waiting_approval/unknown/业务不足不能仅因流结束或原生 COMPLETED 显示业务成功。

记录浏览器证据、命令、实际通过范围及遗留问题，再更新前端 `B2_EXECUTION.md`、实施状态和根目录同步状态。前端 typecheck/lint/build 串行执行，避免 `.next/types` 竞态。无需启动新的 108 项模型评估或真实 GitHub 写入。

## 后端当前证据与限制

后端产品/认证/授权/任务查询/治理回归 **71 passed、2 个既有 OpenAPI warning**；Ruff、格式、锁文件、冻结材料校验通过。两轮原生持久工作流和三个 GET 已通过进程内 HTTP 验证，付费模型调用及 GitHub 写入为 0。细节见 [P4.0 执行记录](../backend/docs/P40_EXECUTION.md)。

offset 分页不提供跨请求快照；旧 blob 历史可能一次读整段会话，已按页缓存；未做大规模负载、真实浏览器或容器部署验收。产品接口可用与 P3 模型质量通过分别记录。
