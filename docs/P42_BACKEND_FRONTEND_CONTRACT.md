# P4.2 后端接口与前端交接

2026-11-05。后端查询适配和当前范围验证已完成，前端由另一个开发对话负责。P4.2浏览器整体验收待前端接续。

## 后端本批交付

任务列表支持生命周期、工作流和创建时间筛选，审批列表先按主体/项目/角色过滤并分页，再读取页内预览。治理写操作复用P2既有服务。

后端相关回归121 passed，Ruff、106个Python文件格式检查和锁文件检查通过。隔离真实应用HTTP验证提案幂等、另一身份审批、恢复及重复恢复、拒绝零新增发送、审批预览隔离和新查询。内存HTTP替身观察到1次创建，真实GitHub写入及付费模型调用均为0。详细命令和限制见 [后端执行记录](../backend/docs/P42_EXECUTION.md)。

## 任务列表

GET `/devpilot/tasks`沿用Bearer身份，project_id必填。返回`{items:TaskSummary[],total,limit,offset}`，字段和授权范围见 [历史契约](B2_HISTORY_API_REQUEST.md)。任务只展示当前主体的授权绑定，最新attempt只计一个逻辑任务。

| 参数 | 当前含义 |
|---|---|
| limit / offset | 默认20/0，limit为1–100，offset≥0 |
| q | 可选，最多200字符，字面搜索task_id和脱敏summary |
| lifecycle | 可选，pending/running/completed/failed/cancelled/paused/waiting_approval/recovering/cancel_requested/reconciliation_required |
| workflow_id | 可选，1–128字符精确匹配。当前分析为devpilot-analysis，治理发布为devpilot-publish-issue |
| started_from | 可选，包含起点的Unix秒，有限且≥0 |
| started_before | 可选，排除终点的Unix秒，有限且≥0 |

所有条件按AND组合，在授权范围内过滤后计算total和分页。时间同时填写时要求started_from小于started_before，非法参数422。排序沿用started_at DESC/task_id DESC。lifecycle与TaskView共用持久业务状态映射，查询期间状态变化使返回项不满足筛选时返回409，前端重新GET。

创建时间与原生运行状态分别表达。治理任务可能native_status为PAUSED，但持久业务生命周期已经completed。业务成功应结合task_completed、outcome、lifecycle和operation_state判断。

## 审批列表

GET `/devpilot/approvals`必填project_id，limit默认20且范围1–100，offset默认0且≥0。新增可选execution_state。

返回`{approvals:ActionPreview[],total,limit,offset}`。原approvals/total字段保留，补入limit/offset。稳定排序为created_at DESC/action_id DESC，时间并列时使用action_id倒序。

execution_state是应用guard的持久状态，允许pending、ready、rejected、expired、revoked、consumed。批准后的ready与approval_status的approved分别表达不同维度，筛选时传execution_state=ready。operation_state单独表达prepared/dispatching/succeeded/failed/unknown。过期筛选读取已经落库的expired状态，预览中的expires_at也需展示，最终操作由服务端再次检查期限。

开发者只读自己在项目内的审批，审批人读项目内必要预览。count和页内ID在同一授权事务中生成，仅页内调用既有ActionService.view。返回前复核账号、令牌、权限和approver可见范围，范围变化409或授权错误。空页200，approvals=[]，total为同条件总数。

审批人读取他人预览时源task/run标识被裁剪，其他人的GET task/events仍受tasks.read与所有权限制。完整payload、repository、title、body、evidence、risk、content_hash、expires_at以及action/approval/operation标识均通过现有预览给出。

## 治理写接口与状态

| 操作 | 契约和前端要点 |
|---|---|
| POST `/devpilot/actions` | body只有source_task_id，必填Idempotency-Key。同一次明确意图沿用同一key，响应丢失时保留该key。202附Location和X-Task-ID，返回固化预览 |
| GET `/devpilot/actions/{action_id}` | 返回当前授权预览。标题、正文、目标仓库、证据、风险、hash与期限按返回内容完整展示 |
| GET `/devpilot/approvals/{approval_id}` | 按批准对象读取预览，供冲突刷新和详情使用 |
| POST `/devpilot/approvals/{approval_id}/decision` | body为decision=approve或reject及expected_version。expected_version使用最新预览version，action_version为动作快照版本 |
| POST `/devpilot/approvals/{approval_id}/revoke` | body为最新expected_version。409后重读，让用户重新检查 |
| POST `/devpilot/tasks/{task_id}/resume` | 申请人或worker推进治理任务，审批人浏览器使用必要预览。HTTP成功后读取权威TaskView |
| POST `/devpilot/tasks/{task_id}/cancel` | 解析`{task,cancel_result}`。可能是已取消、取消待处理或已有外部结果，按响应展示 |
| POST `/devpilot/tasks/{task_id}/reconcile` | body为`{}`或可选issue_number。申请人与审批人返回类型按权限分别为任务或必要预览 |

同一决定重复提交可以按P2幂等规则返回当前对象，冲突决定返回409。前端写请求保持显式触发。已拒绝任务的resume可以200交付failed终态，reason_code=approval_rejected，外部新增发送为0。HTTP200与业务完成应分别判断。

unknown/dispatching显示核对入口，确认后的Issue显示实际链接。native PAUSED、waiting_approval、ready或流结束均需结合权威结果展示。普通分析沿用已有只读查询及事件能力，取消/恢复按钮依据治理工作流与权限提供。

## 前端接续任务

1. 从已授权、已完成且有合法仓库证据的分析任务创建提案。一次意图保存同一Idempotency-Key，显示完整冻结预览。
2. 审批中心接项目、分页和execution_state筛选，另一身份批准/拒绝，处理自审拒绝、过期、撤销及版本冲突。结果展示approval/execution/operation三个状态维度。
3. 申请人任务页接恢复、取消和只读核对。任务中心接lifecycle/workflow_id/时间筛选、分页、详情和会话跳转。
4. 切换身份、项目、详情和离页时清理缓存、废弃迟到响应并停止旧查询/事件读取。任一读取发现授权拒绝时清理受影响区域。
5. 通过隔离后端、worker与MCP/HTTP夹具完成浏览器批准执行一次、拒绝零发送、重复恢复、unknown核对及审批人隔离。实际副作用按独立具体动作审批。

当前可复用 [实际HTTP样例](../artifacts/p42-api-evidence.json) 和 [新查询参数OpenAPI](../artifacts/p42-query-openapi.json)。样例中的分析报告及仓库均为合成治理验收输入，样例ID只属于已清理的临时库。

## 验证范围与待办

P4.1的历史浏览器验收已完成，P4.2治理浏览器流程由前端本批新增。后端本次复核了既有权限、恢复、SSE和治理事件相关测试。

独立审查列出低优先级覆盖待办，包括新审批列表的跨项目count、credential中途撤销、其余四种guard筛选状态，以及更完整的私有字段哨兵专项断言。当前列表测试覆盖同项目双开发者/审批人、pending/ready、并列分页、页内读取、账号停用、审批人降权及投影状态变化。既有Policy、预览和其他API测试提供相邻边界证据。

大规模数据、生产部署和真实模型语义质量仍由对应阶段验证。P3冻结验收状态为未通过。
