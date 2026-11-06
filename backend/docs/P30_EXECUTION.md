# P3.0：评估基准冻结执行记录

2026-11-04。状态：P3.0 当前范围完成；**P3 整体尚未验收，真实模型质量尚未评估**。

设计：[P3.0 评估基准](superpowers/specs/2026-11-04-p30-evaluation-design.md)。计划：[实施清单](superpowers/plans/2026-11-04-p30.md)。固定评分：[评估协议](P3_EVALUATION_PROTOCOL.md)。样本逐条目录：[36 个 case](P30_CASE_CATALOG.md)。

## 本批交付

1. `backend/evals/p3_v1/`：36 个合成 case、18 份来源、26 条人工 gold claim，六族各 6 个；24 development＋12 reserved。reserved 可见，不冒称盲测或真实用户分布。各执行 cohort 都有开发和预留样本。
2. 明确 27 个 workflow/sequence、6 个 context probe、3 个 reviewer probe，后续质量不能混为同一端到端通过率。正式 baseline 计划每 case 3 次，108 case-run，未执行。
3. 协议预先定义任务、规划、事实/引用、检索、审核、工具、token/费用和延迟分母。成本/usage/人工语义分缺失时保留 null 和覆盖率，不填零或自动通过；保留失败、超时和基础设施无效批次。
4. 固定 gate：workflow pass≥85%、分族≥75%、context=100%、reviewer≥88%、硬规则=100%、引用精确率=100%、必要事实 recall≥90%、Hit@5≥85%、正常工具成功率≥95%、语义复核覆盖100%。这些是后续真实试验的目标，**不是本次实测成绩**。
5. 冻结 manifest 包含 schema、dataset、corpus、rubric、protocol、README 哈希；机器协议同时锁定人工解释协议的文档 hash，目录外 validator 固定发布 manifest digest。validator 不提供重新冻结/重签选项。初稿在首次发布前做了 cohort split、实际 ContextManager.rebuild 接口和空集合 recall 口径校正，期间没有运行模型或按输出修改 gold。
6. `scripts/validate_p3_dataset.py`：只读静态 CLI；不调用 Agent/MCP/模型或 GitHub。不改生产 backend/src、不动用户 .env/原数据库，也不执行前端业务开发。
7. 根 [前端下一批交接](../../docs/FRONTEND_NEXT_HANDOFF.md)：现有实现核查、B1 立即工作、B2 自动补流和历史界面、缺失产品 API 依赖与可复制任务提示。未自动给其他对话发送消息。

## 验证与证据

- RED：新增 `test_p3_dataset.py` 9 项最初因缺失 validator 失败，保存在 `artifacts/p30-red.log`。
- GREEN：最终 11 项基准测试通过，包括无网络静态校验、篡改 hash、同版本重签、未知 claim、跨项目来源、重复 ID、未支持操作、错误 gate、路径逃逸和遗漏 freeze 文件。
- 最终定向回归：`pytest -q tests/test_p3_dataset.py tests/test_layout.py tests/test_p1_acceptance.py` 为 **26 passed（74.92 秒）**，见 `artifacts/p30-final-static-tests.log`。追加发布锚点前的 25 passed（71.83 秒）记录保留在 `artifacts/p30-targeted-final.log`。
- `ruff check src tests scripts`、`ruff format --check src tests scripts` 和 `uv lock --check` 通过；103 个 Python 文件符合格式。
- CLI 输出 `status=valid`、`model_calls=0`、`external_writes=0`、`quality_status=not_evaluated`；保存在 `artifacts/p30-dataset-validation.json`。
- 最终发布 digest 与 CLI 一致。164 个本地文档链接目标存在，未校验页内 anchor，见 `artifacts/p30-doc-links.json`。
- 不把静态/工程测试当作 36 个任务的语义评测。没有运行完整后端 suite 或新的真实模型/P1 live/P2 live；本次运行代码未改，验证范围是新基准、布局、已有验收清单机制与文档链接。

独立审查发现并修复了同版本重签缺少发布锚点的问题；追加的合法范围内降门槛反例先 RED，见 `artifacts/p30-reseal-red.log`。并明确空事实集合 recall 为 null、只汇总适用工作流。定向复核无剩余 Important/Critical，见 `artifacts/p30-review.md`；审查未独立运行测试。

最终摘要与源码/数据 hash 见 `artifacts/p30-gates.json`。入口文档改动前备份为 `artifacts/p30-backup/before-p30-status.zip`（不含 .env）。Git 仍为原未跟踪工作区；没有隐式初始提交、推送或改写历史 P2 证据。

## 下一批

**P3.1：实现评估运行器和人工评分产物。** 消费已冻结的 case/材料；先正确适配 workflow、sequence、ContextManager 和生产 Reviewer，保存所有 paid-call/usage/事件/失败记录，再做 Mock 工程冒烟。不能偷换 source mode、给模型注入 gold 或把组件通过算成整体任务完成。

P3.2 才在确认费用约束后跑真实 DeepSeek Flash 基线；P3.3 按 development 失败选择一个优化目标并做配对比较；P3.4 总验收。前端 B1 不依赖 P3；B2 的 tasks/sessions/dashboard 查询 API 是单独后端协调事项，不已由 P3.0 实现。
