# P4.2 后端治理与任务查询执行记录

2026-11-05，后端查询适配和当前范围验证已交付。用户将前端交给另一开发对话，P4.2前端交互和浏览器整体验收待接续。

范围依据 [后端计划](superpowers/plans/2026-11-05-p42-backend-governance-queries.md)，共同契约见 [前端交接](../../docs/P42_BACKEND_FRONTEND_CONTRACT.md)。本批修改后端任务筛选与审批授权分页，治理提案/审批/恢复/取消/核对沿用P2服务。

## 修改与取舍

- product_api.py加入lifecycle、workflow_id、started_from、started_before。组合过滤为AND，时间起点包含、终点排除，参数有限且非负，非法区间422。
- product_queries.py在主体/项目授权范围内使用SQL过滤、计数和分页。workflow_id取最新attempt，生命周期从dp_tasks持久状态映射。状态投影与筛选不一致时409。
- observability.py抽出共用task_lifecycle，既有TaskView与SQL函数使用相同映射，治理已完成但native PAUSED时仍按业务生命周期查询。
- governance/approvals.py增加approval_page。SQL按项目及当前开发者/审批人可见范围分页，仅页内调用既有ActionService.view。返回前复核认证、角色与approver可见范围，防止降权后返回原有total。状态变化时返回409。
- governance/api.py审批列表加入guard execution_state参数，保留approvals/total并补limit/offset，created_at与action_id共同倒序。
- 新增test_task_filters.py和test_approval_queries.py，其他治理写逻辑沿用既有实现。

新查询省略可选参数时保持既有调用字段。审批列表原先先读取全项目预览再切片，现改为授权分页后投影。审批预览保留完整固化payload与角色裁剪。项目列表查询也校验项目注册配置，未知项目404。

## 先失败再实现

任务筛选11项先全部失败，见p42-task-filters-red.log。实现后任务筛选及产品API共39 passed，见p42-task-filters-green.log。

审批查询初始6 failed / 2 passed，见p42-approvals-red.log。其中状态变化测试替身对ApprovalService.view递归调用，导致非业务失败。修正替身后，临时恢复快照中的旧API，仅运行该状态反例，确认旧API返回200而期望409，见p42-approval-state-red.log。恢复当前源码后，审批查询与既有治理API为11 passed，见p42-approvals-release.log。

早期递归失败和完整trace均保留。相关源码快照为artifacts/p42-before.zip与p42-before-hashes.json，Git当前无HEAD，沿用现有目录核查。

## 最终验证

命令目录为backend，使用uv run --locked。

| 验证 | 实际结果 | 证据 |
|---|---|---|
| 产品、筛选、审批、治理、恢复、认证、授权与既有API相关回归 | 121 passed，2个既有OpenAPI warning，91.11秒 | [最终回归](../../artifacts/p42-targeted-release.log) |
| Ruff | check src tests通过 | [静态记录](../../artifacts/p42-static.log) |
| 格式 | format --check src tests通过，106个Python文件 | 同上 |
| 锁文件 | uv lock --check通过，125 packages | 同上 |
| 隔离实际应用HTTP | 原生提案/暂停、另一身份决定、恢复及重复恢复、拒绝无新增发送、预览隔离及新列表查询通过 | [HTTP证据](../../artifacts/p42-api-evidence.json) |
| 实际OpenAPI参数 | 两个GET新参数已注册 | [参数schema](../../artifacts/p42-query-openapi.json) |

相关回归命令为

```powershell
uv run --locked pytest tests/test_task_filters.py tests/test_product_api.py tests/test_approval_queries.py tests/test_approvals.py tests/test_governance_api.py tests/test_governance_events.py tests/test_recovery_api.py tests/test_recovery.py tests/test_auth.py tests/test_authorization.py tests/test_api.py -q
```

HTTP复现命令为`uv run --locked python ../artifacts/p42_contract_probe.py`。使用临时库、测试账号、合成源报告及内存HTTP transport，实际原生治理工作流、审批与恢复服务参与运行。成功操作观察到1次替身创建POST，重复恢复未新增，拒绝路径未新增。真实GitHub写入0，付费模型调用0。unknown核对、SSE结果一致及权限撤销由本次既有相关测试验证。

两个warning均为既有Agno get_config重复OpenAPI operation ID。独立审查未发现Critical或Important问题。

## 低优先级覆盖待办

独立审查指出，新列表测试对source_task_id/run_id/events作缺席断言，source_run_id和凭据/源报告哨兵尚缺独立专项断言。同项目双开发者/审批人、pending/ready、并列分页、页内读取、账号停用、审批人中途降权与状态变化已经覆盖，跨项目列表count、分页中credential撤销及其余四种guard状态筛选尚缺专门用例。当前实现复用已有Policy与白名单投影，相关P2服务及其他接口已有相邻测试证据。

本批将这些项目列为低优先级覆盖待办，P4.2整体验收与前端浏览器联调一起继续收集证据。大规模负载、生产部署与真实模型语义质量由各自阶段验证，P3冻结质量状态为未通过。

## 探针修正和临时目录

探针初稿将审批人任务拒绝预期为404，实际仅approver无tasks.read返回403。随后将已拒绝任务的resume预期为409，实际P2服务返回200交付failed终态。探针已按真实业务契约断言reason_code=approval_rejected，前端契约也明确这一点。

第一次失败触发Windows数据库池占用，临时目录`C:/Users/31212/AppData/Local/Temp/devpilot-p42-11m7488n`未被自动清理。探针已将数据库池关闭移至finally，后续临时目录正常清理。第一次目录的定点清理被自动审批策略以blocked by policy拒绝，目录可能仍保留合成测试数据，未再尝试。

## 后续责任

前端在独立对话按共享P42_BACKEND_FRONTEND_CONTRACT完成B3治理和B4核心任务中心。后端可响应具体接口问题。当前交付为后端适配与当前验证范围，P4.2整阶段浏览器验收继续待前端证据。
