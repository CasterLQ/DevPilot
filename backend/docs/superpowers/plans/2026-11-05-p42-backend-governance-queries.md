# P4.2 后端治理与任务查询实施计划

> 执行采用 superpowers:executing-plans，按任务验证并记录最终一次独立审查。

2026-11-05。目标依据根docs/P4_PHASE_PLAN与P4_NEXT_HANDOFF。用户已划定本对话负责后端，前端由另一对话接续。

## 设计取舍

复用现有FastAPI、Policy、TraceSink和P2治理服务。后端已有完整提案/预览/版本化审批/恢复/取消/核对，主要缺口是任务列表筛选和审批列表授权后分页。新增查询参数和页内读取，前端通过共享契约接入。

任务筛选采用lifecycle、workflow_id、started_from和started_before，与q共同作用。时间使用Unix秒，区间为包含起点、排除终点。lifecycle从同一持久任务状态映射函数得到，与TaskView共用，避免原生PAUSED覆盖已经完成的治理任务。

审批列表沿用approvals和total，补充limit/offset。先按当前主体/角色/项目和可选execution_state筛选、计数和分页，再调用既有ActionService.view构造页内预览。排序created_at DESC/action_id DESC。execution_state使用持久guard状态pending/ready/rejected/expired/revoked/consumed。审批人可读取项目内必要预览，开发者只读本人。

## 约束与审查重点

- 变更集中于backend/和共享docs，Git无HEAD时使用本批快照核查。
- 实验使用隔离临时数据及受控工具替身，真实外部写入和模型费用按各自批次授权处理。
- 保留现有请求/返回字段，省略新筛选参数时行为兼容。
- count和页内ID在同一授权读取事务中生成，返回前复核账号、令牌、角色和可见范围。
- 筛选以持久业务状态为准，最终TaskView与筛选不一致时返回409要求重新GET。
- 审批预览复用既有脱敏与角色字段裁剪，不返回源报告、任务流或凭据。
- P3冻结质量状态为未通过，长期质量继续由原始报告管理。

## Task 1 任务筛选

- [x] 新增test_task_filters.py，复用隔离product fixture，覆盖AND筛选、分页total、时间边界、非法时间和lifecycle、当前attempt及治理COMPLETED/native PAUSED。
- [x] 先运行失败测试，再实现product_api.py参数与product_queries.py授权SQL过滤。
- [x] 从observability.py抽取共用task_lifecycle映射，TraceSink和SQL调用同一函数。
- [x] 运行任务筛选和既有产品API回归，保证无筛选调用兼容。

## Task 2 审批授权分页

- [x] 新增test_approval_queries.py，覆盖同项目双开发者/审批人、并列时间、空页、execution_state和仅页内预览读取。
- [x] 先失败，再实现ActionService.list及governance/api.py参数，替换全列表逐个读取后切片。
- [x] 返回前复核可见范围变化，补停用/降权及预览裁剪测试。跨项目count与更完整哨兵专项断言记录为低优先级覆盖待办。
- [x] 运行审批查询及现有审批/治理/恢复接口定向回归。

## Task 3 后端联调证据与前端交接

- [x] 复用已有P2受控测试验证幂等提案、版本化决定、重复恢复、拒绝零发送和unknown只读核对。
- [x] 保存隔离HTTP响应与实际OpenAPI参数，运行相关回归、Ruff/格式/锁文件检查。
- [x] 完成一次独立后端审查，重要发现补受控反例后集中修复。
- [x] 新建P42_EXECUTION和共享P42_BACKEND_FRONTEND_CONTRACT，明确后端已验证与前端待联调。
- [x] 同步共享入口和长期进度，P4.2整体验收由前端浏览器闭环接续。

## 实际退出记录

后端相关121 passed、2个既有warning，Ruff/106文件格式/锁文件检查通过。隔离原生治理+内存HTTP替身验证成功仅1次发送、重复恢复无新增、拒绝零新增。独立审查无Critical/Important，专项覆盖待办见[P42_EXECUTION](../../P42_EXECUTION.md)。前端由另一对话完成P4.2浏览器验收，P3冻结状态为未通过。
