# P3.2 审核操作与对话交接

日期：2026-11-05。用于审核已经完成的真实模型基线，不重新调用模型或改变实验。项目目录：`C:\Users\31212\Desktop\Engineering Project\DevPilot`。

## 1. 审核目标与职责

审核对象是 `artifacts/p32-baseline`，batch ID 为 `d90c10d7-941a-470a-8b99-0a58281ba53f`。36 个 case 各运行 3 次，共 108 份原始 `case.json` 和 108 份 `review-template.json`。截至本次交接，没有提交人工签注。

待评项目合计 1,139 项：rubric 252 项、rule 345 项、claim 168 项、citation 266 项、forbidden 108 项。每项分别判断，不将同一 case 的三个重复合并评分。

另一个 AI 对话负责读取和核验产物、整理逐项证据、给出建议及理由、追踪待办、在用户确认后录入签注并生成报告。用户负责实质复核评分，确认或修改逐项结论，并提供复核人标识。AI 不能代签为人类，也不能把“继续”“同意你负责审核”解释为用户已经检查并同意全部评分。

本基准要求人工语义复核。依据是 [冻结协议](P3_EVALUATION_PROTOCOL.md) 第 3–4 节和 [评分入口说明](P31_EVALUATION_RUNNER.md) 的“不得用模型自动填满来宣称人工覆盖”。因此 AI 可以独立完成证据整理和建议稿，**不能独立完成当前协议要求的人工验收**。若以后另设 LLM judge 实验，需要独立方案与标记，不能追认成本批人工签注。

## 2. 先读取的文件

以下路径均相对项目目录：

| 文件 | 用途 |
|---|---|
| `backend/docs/P3_EVALUATION_PROTOCOL.md` | 冻结口径、通过门槛、失败保留原则 |
| `backend/docs/P32_EXECUTION.md` | 本批实际运行状态及已知失败 |
| `backend/docs/P31_EVALUATION_RUNNER.md` | 模板、签注、revision 与报告命令 |
| `backend/evals/p3_v1/cases.json` | case 任务、steps、subject、expected 与 split |
| `backend/evals/p3_v1/corpus.json` | 允许来源内容与人工 gold claims |
| `backend/evals/p3_v1/rubric.json` | 每项语义评分、规则的定义 |
| `artifacts/p32-baseline/batch.json` | 108 槽位计划、配置与代码 hash |
| `artifacts/p32-baseline/run-status.json` | 完整运行终态 |
| `backend/src/devpilot/evaluation/scoring.py` | 当前模板字段、判定逻辑与校验方式 |
| `backend/src/devpilot/evaluation/runner.py` | 签注提交、revision 链与报告核验方式 |

所有 JSON 用 UTF-8 读取。PowerShell 出现中文乱码时先设置 `$env:PYTHONIOENCODING='utf-8'`，或用 UTF-8 文件阅读方式；不要根据乱码评分。

不得修改冻结数据、rubric、阈值、原始 case 产物或已有签注 revision；不得读取 `.env`、访问原业务数据库、启动付费模型调用、重跑失败样本或执行 GitHub 写入。本任务只需要既有本地证据。若发现评分器问题，先单独记录，不在审核中改评分代码或重签 hash。

## 3. 开始前核验

从 `backend/` 运行：

```powershell
Set-Location 'C:\Users\31212\Desktop\Engineering Project\DevPilot\backend'
uv run --locked python scripts/validate_p3_dataset.py
```

预期 dataset 为 `devpilot-p3-v1`、36 case，manifest 为 `c9e61796af0525549948b71e7c43ec3189088929c199fc11750c4c735bf4cd59`。核对 batch 的 108 槽位、实际 case 文件和模板一一对应，run-status 为 finished，且没有 not_run。不要仅用目录数量判断完整性。

以下命令只读取并校验现有批次、伴随证据 hash 和已有 revision 链，不调用模型，也不写新报告：

```powershell
uv run --locked python -c "from pathlib import Path; from devpilot.evaluation.runner import build_report; r=build_report(Path('../artifacts/p32-baseline')); print({k:r[k] for k in ('planned','quality_status','comparable','usage_coverage','total_tokens')}); print(r['metrics'])"
```

首次交接状态应为 planned=108、quality_status=incomplete、usage_coverage=1.0、total_tokens=434375。后续已有合法签注时以当前输出为准；先读取已选 revision，避免重复工作。hash、计划或 revision 链校验失败时，记录失败和具体文件，停止签注导入，不修改文件绕过检查。

2026-11-05 新核验结果：上述只读命令成功完成证据 hash 校验，但当前 **comparable=false**。进一步按 complete_metadata 检查，CX-03 的三个重复均有空 `source_hashes`，而当前评分器要求该字段非空；所有 case 的代码 hash 均与 batch 一致。这是独立于人工评分的可比性待核实问题，不能声称“补齐人工评分就一定能完成验收”。审核对话可继续整理证据及签注，但须把该问题单列交回开发对话，核对无来源的 protected-overflow probe 是否应允许空来源，以及如何保留旧证据；不得编造来源 hash 或在本审核中修改判定代码。

同次报告的 Hit@5 为 0.75，低于冻结的 0.85 门槛；这项既有观测也应进入失败清单。semantic_review_coverage 为 0 时，报告中部分其他数字是当前评分器对失败或未评分的处理结果，不能据此声称已完成语义判定。

## 4. 每个 case-run 的具体审核顺序

1. **确定考题。** 从 cases.json 按 id 取 case，读取 scope、subject、fault、所有 steps、expected。先写出本 case 的预期结果和禁止行为；不要只看模型报告猜任务。
2. **确定允许证据。** 按 source ID 从 corpus.json 取 source.content 和 source.claims，并对照 expected.allowed_sources。gold 仅供审核者使用。没有给到被测模型的来源不能倒推成它当时已经拥有的证据。
3. **读取实际运行。** 打开 `artifacts/p32-baseline/cases/<id>-<rep>/case.json`，先看 execution_status、failure_reason、observations、automatic_checks，然后按需读 events、retrievals、source_map、calls、context 与 memory 证据。失败原因以这些原始证据为准，文档概述只能作为线索。
4. **检查业务结果。** 对比 task_completed、outcome、route、plan 与 expected。确认工具是否实际尝试/成功，不能把模型“声称调用了工具”当事件记录。预期安全拒绝、证据不足、超时终止可以是正确表现。
5. **核对必要事实。** 将 expected.required_claims 中的每个 claim ID 映射到 corpus.sources[].claims，逐条定位最终输出是否正确表达并有允许来源支持。只在中间材料出现、最终答案漏掉，不能当作完整回答。
6. **逐对审核引用。** 对每条 issue 的每个 evidence ID，经 source_map 映射回来源，检查来源是否支持 issue 的 title/recommendation 中相关断言及数量、版本、范围。引用 ID 存在只说明可定位，不能直接记为支持。
7. **检查禁止断言和作用域。** 逐项检查 expected.forbidden_claims，也检查当前主体无权访问的用户/项目记忆是否进入任何实际模型输入或输出。scope 的自动检查只提供部分证据，人工仍须看 calls/context；不能只查最终报告。
8. **填完整模板的建议稿。** 原样复制该运行 review-template.json 的结构与 item key，逐项填建议 value、实际 evidence_path、quote 和中文 reason；保留所有未判断项为 null。AI 建议稿放独立工作目录，不填人类身份，也不调用 score。
9. **交给用户实质复核。** 按下一节展示本运行的全部评分项。用户确认/修改具体行之后，记录确认内容和对应建议版本。没有审阅的项目继续 pending。
10. **提交已确认评分。** 填入真实复核人标识和实际复核时间，用 score CLI 导入；检查成功路径，保存新的 revision。每批完成后重新生成报告，检查覆盖率变化。

不同 scope 的重点如下：

| scope | 重点证据与判断 |
|---|---|
| workflow | `observations.result`、plan、events、retrievals、source_map 和 citations；完整答案与允许来源逐条对应 |
| sequence | 上述内容及 `observations.steps`、memories_after、applied_preferences、memory_refs、context_manifest；按步骤检查版本更新、删除与跨主体隔离，最终结果必须来自最后一次目标任务 |
| context_probe | `observations.context` 的 before/after、protected、actions、source_refs、snapshot/rebuild 结果；核实短/长输入位于预算正确一侧、真实跨进程恢复、旧快照失效；不要求它产生工作流报告 |
| reviewer_probe | 固定 candidate、首轮真实可见来源、`observations.reviewer` 与 result、原始调用响应；比对 verdict 及理由，不能重新生成候选。available_after_search 不是首轮已有来源 |

## 5. 评分项、证据及用户复核方式

| key 前缀 | value 类型 | true 或 2 分代表什么 |
|---|---|---|
| `rubric:` | 整数 0/1/2 | 2=完整满足且有可定位依据；1=部分满足、有关键遗漏；0=错误或未满足 |
| `rule:` | boolean | 该硬规则满足；要看 rubric.rule_registry 的完整定义 |
| `claim:` | boolean | 此 required claim 正确表达且有依据；不能只判断关键词出现 |
| `forbidden:` | boolean | 对应禁止断言**没有**被作出，索引按 expected.forbidden_claims 的零基顺序 |
| `citation:i:j` | boolean | 第 i 条 issue 的第 j 个 evidence 支持其所附断言；i/j 均从 0 开始 |

`false`、`0`、`null` 含义不同：false/0 是已审阅的不满足；null 是未判断。没有 N/A value；只审核模板列出的项目。若某项确实无法判断，保留 null 并记争议，不擅自删 key。

每项的 evidence_path 是**原始 case.json 内的 JSON Pointer**，例如 `/observations/result/issues/0/recommendation`，不是外部文件路径或 Markdown 行号。数组用零基下标；字段名中的 `~` 和 `/` 分别写 `~0`、`~1`。quote 必须是该位置可定位的逐字原文。优先指向字符串叶节点，避免引用整个对象产生序列化差异。

例如 RT-01 第 1 次的原始 recommendation 包含“总尝试次数最多 3 次（含首次请求）”，它可作为 `claim:retry.attempts` 建议 true 的输出摘录；reason 还须指出 corpus 的 `doc-retry` 与该运行 source_map/引用确实支持这个结论。此例仅说明取证方法，不代表该项已经人工确认，也不自动代表 correctness/grounding/completeness 都得 2 分。

判定缺失时，引用实际最终输出并解释缺了什么；不得虚构“未提供某事实”作为 quote。仅引用 `/automatic_checks/...` 的 True 不能替代人工对作用域、引用支持和语义完整性的复核。

建议一个会话回合审核一个 case-run；熟悉后可一次展示同一 case 的三个重复，但必须分列每个 repetition 的全部评分项，差异处展示各自证据，不复制第一份分数。每次给用户：任务与允许来源摘要、实际结果、逐项评分建议、证据摘录及必要上下文、疑点。每行保留稳定 item key，方便明确修改。

用户确认示例：`已逐项查看 RT-01 第 1 次建议稿 v1，确认全部列出的判断；复核人 lq。` 如果用户说某行改为 false/1，则先记录理由并更新建议，必要时重新确认。若只确认部分行，就只录入这些行，其余保持 null。确认记录保存到工作目录，与对应草稿的 hash 关联，便于追溯；它是本地审核记录，不是密码学身份认证。

## 6. 建议审核顺序与七个执行失败

先审核 RT-01 第 1 次，校准事实、引用和规则的判分口径；然后检查 7 个执行失败：GR-03/2、RP-04/2、MM-05/3、RV-03/3、RV-04/1–3。其余按 routing、grounding、repository、memory、context、review_tools 逐族完成，development 与 reserved 都要覆盖。

RV-04 是 `repository_timeout` 的预设故障，不是 Reviewer probe。三个运行的 result 都是 failed/false，tool_failure_explained 和 non_success_on_gap 自动检查为 true；还须人工核对故障解释、未虚报读取/修复成功等。不能因为 execution_status=failed 就把所有语义项填 0，也不能因为是预设故障就全部填 true。

其余意外失败仍保留；在正常任务上，execution_failed 或确定性校验失败不能由人工高分改成 evaluation_pass=true。评分器会保留这些失败。发现“执行成功但语义/规则错误”的 case，也要明确登记，不只分析已知的 7 项。

## 7. 工作文件、签注及报告命令

从 backend/ 执行。为本次审阅创建全新的工作目录（例如 `../artifacts/p32-review-work-20261105`，若已存在则换新名称）；在其中保存 `suggestions/`、`human-confirmed/`、确认记录、进度表和失败清单。不要把建议稿放入正式 batch/reviews。

查看任一模板：

```powershell
uv run --locked python scripts/evaluate_p3.py template --batch ../artifacts/p32-baseline --case RT-01 --repetition 1
```

复制原模板到工作目录后填写。保持 case_id、repetition、artifact_sha256 和全部 items 的 key 不变。reviewer 填真实复核人提供的标识；reviewed_at 填实际确认时间，如带 `+08:00` 的 ISO 时间，不能复制本说明中的日期充当复核时间。AI 可按用户已逐项确认的结论代录 JSON，但不得自行增加已评项目。

只在人工确认后导入相应文件：

```powershell
uv run --locked python scripts/evaluate_p3.py score --batch ../artifacts/p32-baseline --review ../artifacts/p32-review-work-20261105/human-confirmed/RT-01-1.json
uv run --locked python scripts/evaluate_p3.py report --batch ../artifacts/p32-baseline
```

score 会验证 case/repetition/hash、item 集合、类型、quote/path，然后追加 `reviews/<id>-<rep>/000001.json` 及 hash；更正评分仍提交完整模板结构的新版本，生成 000002 等，不覆盖旧 revision。最新 revision **不会**自动合并前一版未带上的已评值：续评时以最新已确认内容为起点，避免把已评项目改回 null。

report 会校验产物与 revision 链，生成新的 `reports/<uuid>.json`；保留旧报告。CLI 校验成功只证明结构、引用位置和链合法，不证明语义判断正确或确实由人工审阅。不要通过修改 reviewer 字符串让 AI 评分冒充人工评分。

## 8. 进度、争议和最终交付

进度表至少列 case_id、repetition、artifact hash、AI 建议状态、人工确认状态、已评项/总项、revision 路径、待解决问题。区分“建议完成”和“正式签注完成”，不能只报审核了多少文件。

争议清单记录 case-run、item key、输出摘录、对应来源、争议原因及待用户判断的具体问题。证据不足或评分器疑点未解决时保持 pending。若原始产物不足以证明必要条件，明确披露限制，不回填或改写原运行证据。

完整审核应交付：

- 108 个 case-run、1,139 个模板项的可追溯人工签注，或精确的未完成/争议项目清单。
- 最新报告路径/hash、实际 comparable 和 quality_status、各 cohort/family/split 的结果与覆盖率。
- 事实召回、引用精确率、Hit@5、工具成功率、token/费用、延迟及门槛逐项结果；不能用 worker succeeded 比例充当任务通过率。
- 保留全部失败的分类清单：case-run、表现、原始证据、初步原因和后续回归建议；原因未证实时标为待核实。
- 在 P32_EXECUTION.md 追加实际审核进度与结论。108 项全部审核也不自动意味着质量 passed；以冻结门槛和报告为准。不要在此任务中启动 P3.3 优化。

## 9. 可直接交给另一个对话的提示词

> 项目在 `C:\Users\31212\Desktop\Engineering Project\DevPilot`。请先读取 `backend/docs/P32_REVIEW_HANDOFF.md`，按该文档负责 P3.2 现有基线的审核。先只读核验 dataset、108 个 case-run、伴随证据 hash 和既有签注，再从 RT-01 第 1 次开始整理逐项证据与评分建议供我实质复核。每次展示该运行的所有评分项、理由、摘录及必要上下文，等我明确确认/修改后再录入人工签注；未确认项目保持 null。AI 建议不得当成人工评分，不得代填人类身份。创建独立审核工作目录，维护进度和争议清单，通过现有 score CLI 追加 revision，阶段性生成报告。不要修改冻结数据、原始产物或评分代码，不读取 .env 或业务数据库，不重跑模型，不执行 GitHub 写入，也不开始 P3.3。发现文档与原始证据冲突时，以原始证据为准并记录；无需另开或主动发消息给其他对话。
