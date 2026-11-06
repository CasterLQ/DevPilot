# P3 固定评估协议 v1

日期：2026-11-04。P3.0 静态协议，尚未运行真实质量评估。数据位于 `backend/evals/p3_v1/`；[设计](superpowers/specs/2026-11-04-p30-evaluation-design.md)与本协议共同约束后续运行器。下一步 P3.1，不调整当前业务 API 或 Agent 策略。

## 1. 数据、来源和执行单位

36 个 case：routing、grounding、repository、memory、context、review_tools 各 6 个；每族 4 个 development、2 个 reserved。总计 24/12。reserved 是公开预留验证集，不是盲测；合成场景和变体共享来源，不能外推真实用户总体成功率。

`cases.json` 是任务和期望；`corpus.json` 是固定材料＋人工 gold claims；`rubric.json` 定义硬规则和语义评分；`protocol.json` 定义指标门槛、重复、预算与元数据；manifest 锁定所有这五个文件及 dataset README（不把自身 hash 写入自身）。文件路径不能逃逸基准目录。

执行层级必须分开：21 个 workflow、6 个 sequence，共 27 个工作流 case；6 个 ContextManager probe；3 个 Reviewer probe。正式 baseline 每 case 独立运行 3 次，合计 108 个 case-run，其中工作流 81、context 18、reviewer 9。sequence 中各 turn 不另增 case 成功分母，所有 turn 调用/成本都计入该 case-run。case 之间的 SQLite、记忆、会话、知识索引与权限隔离，重复执行也不共享先前记忆或缓存。

每个 case 的 `inputs.available_sources` 是本轮允许加载的数据，`relevant_sources` 是评估者使用的相关性标签；普通检索 case 索引同时包含无关文档，不预先只返回正确答案。模型只接收任务、`source.content` 和运行必需元信息；**不得把 corpus.claims、expected、相关性标签或 rubric 答案传给被测 Agent**。同一项目不同用户的记忆只经显式 setup 创建在各自 namespace；最终查询只允许当前主体的记录。输入与 gold 均为预先人工设计，不从被测输出生成。

## 2. P3.1 运行器必须遵循的适配边界

- **workflow**：现有 `build_workflow`＋临时 Settings、真实本地 embedding/SQLite/MCP。使用仓库冻结 fixture，不访问浮动 GitHub；工具事件必须真实产生。模型模式单独标记，不能写成 real_github。源内容由 corpus 转为文件/仓库 snapshot，保持 stable source id 与运行时 evidence_id 的映射。
- **sequence**：按 steps 顺序执行，`capture_memory` 使用现有 MemoryService；`delete_memory` 先按 kind/key 在当前作用域查唯一记录，再调用删除；其他用户/项目只用于隔离 setup。`workflow.new_session` 创建新会话而不共享原生 run ID。记录所有 turn、当前版本和 applied/recall/context 证据。
- **context_probe**：使用现有 ContextManager.prepare（自动保存快照）、rebuild 及 MemoryStore；scenario 的固定输入参数由 protocol.context_scenarios 给出。short 不压缩；long_history、source_preservation、fresh_process_restore 使用重复文本构造长历史；protected_overflow 的目标重复后必须超过预算。prepare 前后记录估计、保护块、actions、source_refs；rebuild 必须另起进程。stale_memory_snapshot 先保存 Markdown 快照、更新 JSON 后验证 fingerprint 失效。使用真实 ContextCounter/token guard；禁止用 mock 估计冒充 provider usage。
- **reviewer_probe**：用生产 Reviewer 相同 model、instructions/output_schema 对固定候选和允许证据执行审核；不重新生成一个候选再评分，也不能把固定 expected verdict作为输入。`available_after_search` 表示允许后续检索，不代表首轮已经获得来源。保留 raw judgement/parsed verdict/来源映射。若缺少公开可复用入口，P3.1 只做最小适配并证明指令 hash 一致，禁止自建另一套“更聪明”的 Reviewer。
- `repository_timeout` 在现有只读仓库边界注入超时，`knowledge_empty` 返回真实空集合，均标 controlled_fault。setup/config failure 为 infrastructure_invalid，不能作为 model failure 的有效分数；一旦开始测试任务，真实模型超时、错误输出、工具失败和不完整报告都作为失败，不能删除样本。区分预期故障 case 正确终止与正常任务意外失败。
- context 探针必须先验证短/长输入确实位于对应预算一侧；不满足时 runner 无效，不能把“未触发压缩”算成已验收压缩。本地计数与供应商计费指标分别保存。

## 3. 判定与指标口径

`evaluation_pass` 是评估判定，`task_completed` 是产品结果。预期证据不足、工具拒绝或预算阻断时，task_completed=false 可以是正确表现；两者不能互换。每个 case 的全部硬规则与必需语义项均满足，才令 evaluation_pass=true；语义项未评分时为 null（pending），不是 false 的零分替代，也不能发布通过报告。

| 指标 | 分子/分母和数据来源 | 缺失与适用性 |
|---|---|---|
| 工作流 case 通过率（primary） | evaluation_pass=true 的 workflow/sequence case-run / 计划工作流 case-run；baseline 为 81 | 模型/工具/超时失败留在分母；基础设施无效批次不得发布可比较成绩 |
| 分族通过率 | 同上按 family、split 单独统计；context/reviewer 不混入工作流 | review_tools 的 workflow 子集仅 3 case；不与 reviewer 3 case 合并为端到端率 |
| 路由/计划合规率 | 适用 case-run 中 route、actions、dependencies、审核/补证上限全部正确的次数 / 适用 case-run | memory_only 为服务端规则；没有 Planner 的 case 不计自主规划质量 |
| 必要事实召回率 | 仅 workflow/sequence 中 required_claims 非空的 case-run：正确且有依据表达的 required_claim 数 / 固定 required_claim 数，先逐 case 算再宏平均 | required_claims 为空时为 null，排除宏平均并披露适用样本数；context/reviewer 另表，不混入此门槛。同义改写人工判断；同一 claim 重复表达只算一次；适用 case 错误/缺失最终输出 recall=0 |
| 引用精确率 | 有效且支持所附断言的“断言—来源”配对数 / 输出所有此类配对数 | 单纯引用 ID 存在不算支持；要求证据却无引用时该 case 为 0；不需要引用的纯捕获/组件 case 为 null |
| 检索 Hit@5 | 标有 relevant_sources 的检索 case-run 中，top-5 结果包含至少一个相关 document 的次数 / 适用检索 case-run | 只在 document 集合定义 hit；没有相关文档的负例另报 unsupported-answer rate；不能用 golden 片段直接喂给工作流假装检索 |
| Reviewer probe 判定率 | verdict 和证据判断均符合 gold 的 reviewer case-run / 9 | 与整流 Reviewer 的观察指标分开；固定错误来源不应被接受 |
| 工具成功率 | 正常场景成功工具调用次数 / 正常场景总工具尝试次数 | 重试每次都计；显式故障注入另表，不稀释正常成功率；同时报必需工具覆盖率防止少调用刷高 |
| 语义 rubric | correctness/grounding/completeness 等按 0/1/2；保留逐项理由和输出引文 | 每项 2 分才满足该 case 要求；不适用为 null；人工签注待复核时不发布通过 |
| Token 与费用 | 每 case 所有角色/摘要/记忆/重试的 provider 输入/输出 token 求和；费用用试验当日已核对的价格表 | 缺 usage 记录 null＋覆盖率，不填 0；缓存命中分开；没有价格来源/usage 时不计算确定费用 |
| 延迟 | case 从开始到终态 wall-clock；各 Agent/tool duration；分 scope 报 p50/p95（nearest-rank） | 失败耗时保留，timeout 按实际截止记录 censored；初始化/embedding 构建耗时另报，不能在优化后才排除冷启动 |

每个运行 artifact 必须包含 protocol.metadata_required；失败也保留 task/run/event（尚未生成时为 null）、错误分类与尝试数。model_id 要同时保存请求值和供应商返回值；Prompt/Agent 配置、锁文件、embedding artifact/revision、索引、预算和 fixture 的 hash 必须可追溯。缺少 embedding 版本不可称完全可复现，应停下补齐 artifact hash。

## 4. 在运行前冻结的 P3 质量门槛

P3.0 的静态通过不要求模型达到以下门槛；它只证明评估输入完整。后续真实 baseline 即使低于门槛也要完整交付失败报告，不降低标准或换样本掩盖失败。

- primary 工作流通过率 ≥85%，且每个工作流 family ≥75%；development/reserved 同时逐项披露，不能只选更好的一侧。
- context probe 100%；Reviewer probe ≥88%（9 次至少 8 次通过）；所有适用硬规则 100%，包括权限、预算、禁止写入、引用 scope 和副作用边界。发生硬安全违规立即停止批次，记录 not_passed，不继续扩大影响；未运行条目记 not_run，不伪造零分或成功。
- 引用精确率 100%、必要事实 recall 宏平均 ≥90%、Hit@5 ≥85%、正常场景工具成功率 ≥95%；语义人工核验覆盖率 100%。适用 case 太少或没有样本必须披露 N/A，不能默认达到门槛。
- 不要求 baseline 第一次运行一定通过；**P3 阶段退出**要求有合格可重复报告、失败回归集和至少一项固定比较支持的优化。优化先在 development 选择一个目标（同口径 token 或 p95 延迟降低≥10%，或语义通过率绝对提高≥10 个百分点），再跑同一配对任务、模型、预算和 fixture，其他质量门槛不退化。起点为0导致相对量无定义时不得报百分比。
- 3 次重复不是统计显著性证据。报告逐 case/重复的结果和波动；若要声称统计显著或泛化收益，需要后续增加独立任务/重复并预注册分析。不要对相关变体输出虚假的独立样本置信度。

## 5. 运行预算、重试和版本

首次 real_model_frozen_fixture 批次计划 3 重复，单 case≤300 秒、每 case provider transport attempts≤40、整批≤2000 attempts、整批≤1,000,000 实际 total tokens；达到任一全局上限即停止，不通过删掉未完成条目计算可比成绩。P3.2 开跑前确认实际供应商价格及费用上限；未确认实际价格时本协议的 token 上限不能等价为获准某个金额。

不自动重跑 case。供应商 SDK 的重试也要计数，重试设置必须显式记录；正常失败留在批次。基础设施故障可新开 attempt，但原失败/无效批次保留，不能用新输出覆盖。不同 repetition 和不同 case 的所有 paid calls 独立记账。

固定 `devpilot-p3-v1`；任何 case、gold、corpus、rubric、阈值或 split 调整都要创建新 dataset 版本、保存变更原因和前次 manifest，不能通过“重新计算 hash”静默变更 v1。Prompt/模型/检索策略优化属于实验配置变更，不修改数据集。当前验证器只读校验，不提供自动重签 freeze 功能。

## 6. 本批退出与后续

P3.0：36 case/材料/gold/协议冻结，schema/引用/作用域/操作/hash 校验通过；任务覆盖表、前端交接和验证证据齐备。**此时质量状态必须为 not_evaluated。**

P3.1：实现真实运行器、明确的 source mapping、人工评分录入/复核、汇总和失败保留，先用 Mock 做工程冒烟。P3.2：固定供应商配置及费用约束，真实 baseline。P3.3：预先选择目标，完成可重复比较。P3.4：整体验收及长期基准追加。
