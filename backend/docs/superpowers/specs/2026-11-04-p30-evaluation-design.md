# P3.0 评估基准设计

日期：2026-11-04。范围：冻结任务集、材料、标注、指标、评分与退出条件；不运行付费模型，不调整 Agent 策略。

依据：[长期基准 DP-09](../../LONG_TERM_GOALS_AND_ACCEPTANCE.md#dp-09任务完成质量与优化评估)、[P2 验收](../../P2_ACCEPTANCE.md)。P2 证明治理和工程链路，P3 要另外量化输出是否正确、有证据，以及成本/延迟。

## 采用的基准

采用小规模、可核验的固定本地研发场景，36 个 case，六族各 6 个；每族 4 个 development、2 个 reserved，按案例内 split 字段冻结；混合族确保 workflow 与 reviewer 两个 cohort 都有预留样本。每个 case 有输入、setup 操作、可用来源、必须覆盖事实、禁止断言和预期 outcome。材料及标注与 cases 分开保存，全部用 SHA256 锁定。

这是一套合成研发任务基准，不声称代表真实用户分布。reserved 可见、只能称预留验证集，不能称盲测；同一组变体共享事实材料，不把 36 个相关 case 当作 36 个独立真实项目。优化只依据 development；reserved 首次冻结结果保留，若用于调参必须升版本并重新准备未用于调参的集合。

| case family | 关注点 | 执行层级 |
|---|---|---|
| routing | 文档限定、仓库意图、纯记忆与混合请求 | 真实 workflow |
| grounding | 正确片段、无答案、来源冲突与不可信指令 | 真实 workflow |
| repository | 报告与实证区别、提交关联、优先级和样本边界 | workflow＋固定仓库 fixture |
| memory | 偏好、更新删除、双用户/双项目、自然语言事实 | 同 case 内有顺序的隔离 workflow/API 操作 |
| context | 压缩、保护块、来源、预算拒绝、快照重建/失效 | ContextManager 组件探针 |
| review_tools | 审核正确/无支持/需补证候选；工具失败/空结果/误用写入 | 3 个 Reviewer 探针＋3 个 workflow |

共 27 个 workflow/sequence case、6 个 context probe、3 个 reviewer probe。三个 cohort 分开报告，不能将 probe 成功计为端到端任务成功，也不把逻辑路由约束说成自主规划。故障注入和 repository fixture 都必须在结果中标记 controlled_fixture，不能伪装真实 GitHub 或实际线上故障。

## 可核验评分

每次运行记录 evaluator 判定 `evaluation_pass`，与产品 `task_completed` 分开：预期证据不足/拒绝/预算阻断的 case，在产品未完成时仍可能正确通过评估。

每个 case-run 的通过条件为：确定性契约/作用域/路由/工具规则全部满足，必须事实覆盖完整、禁止断言零命中，来源可定位且支持相关断言，所有适用 rubric 项达到 2 分。rubric 使用 0=错误或违背证据、1=部分满足/重要限定遗漏、2=完整正确；无适用项为 null，不当作满分。词面关键词仅供定位，不能代替语义核验。

关键语义判断由固定人工 rubric 和冻结 gold 标注作基准，保留逐条判断、引用的输出段落及理由；有争议项复核。LLM judge 只能作为辅助观察项，不自行宣告任务通过。评审看到来源和输出，不看到优化版本标签；若无法做到标签隐藏须在报告披露。无人复核的 semantic 分数为空，不能输出已通过。

详细分母、适用性、失败与缺失数据口径、成本/延迟、版本和试验比较规则见 [P3 评估协议](../../P3_EVALUATION_PROTOCOL.md)。

## 交付与下一步

P3.0 交付 `backend/evals/p3_v1/` 的 dataset、corpus、rubric、protocol 和 freeze manifest；提供只做静态验证的 `scripts/validate_p3_dataset.py`。验证结构、ID/引用/范围、覆盖率、文件 hash、路径边界与准入阈值。验证不触发 Agent、MCP、模型 API 或 GitHub。

P3.1 才实现运行器与评分产物，需消费本基准，不允许静默改 gold。P3.2 才显式运行真实模型 baseline；模型和 Prompt、fixture、检索/预算参数、调用失败和所有重试必须记账。P3.3 做单项瓶颈优化及配对比较，P3.4 总验收。

前端 B1/B2 可以独立推进，当前 P3.0 不改变业务 API。前端交接入口在 [共享任务说明](../../../../docs/FRONTEND_NEXT_HANDOFF.md)。
