# P3.3 执行记录

2026-11-05。状态：实施中，未宣称达到验收。

用户选择推荐组合路线并要求直接推进；新增真实模型调用累计费用上限$3 USD。主目标为development工作流语义通过率绝对提高≥10个百分点；冻结阈值不变。

范围与步骤见[设计](superpowers/specs/2026-11-05-p33-quality-optimization-design.md)和[计划](superpowers/plans/2026-11-05-p33.md)。

## 决策与进度

- Ruling: 无Git HEAD，使用本地源码快照保存修改前状态，不创建隐式初始提交；代价是没有commit级回滚，使用快照与逐文件hash审计。
- Ruling: 用户明确“采用推荐路线，直接推进”，按其授权在当前对话实施，不重复要求阶段间确认。
- 原基线正式签注108/108、1,139项，原scorer工作流44/81、开发工作流27/54；CX-03元数据和引用聚合是评估口径修复，不能算作Agent优化收益。

## 本地实现与验证（在线运行前）

- 评分器7项新反例先5 failed/2 passed（`artifacts/p33-scoring-red.log`），修复后连同既有评分/记账测试34 passed。source_hashes精确匹配本case实际材料的集合与内容hash；因此CX-03合法空映射可用，其他缺漏/伪造继续拒绝。引用配对统计与必需引用缺失门禁分别计算，不放宽100%要求。
- 新源码检索补充有持久化catalog的通用词面候选，保持项目路径/当前内容hash核验与min_score门槛；生产Reviewer及probe共用校验函数和角色指令，额外提供review_mode与实际local_search_available能力，不传gold。稳定语言偏好应用、空证据限制语和生产失败阶段说明均有一般行为反例。
- 首轮完整回归343 passed、1 failed、1 skipped、1 warning：既有删除偏好测试因新增系统指令静态出现Markdown而触发。已改成通用“输出格式”，原测试单独RED→GREEN；保留首轮失败日志，不改测试规避断言。
- 独立只读审查发现catalog正文完整性、词面候选阈值、模型失败阶段三个问题。均分别复现RED并修正；最新22项新增定向通过。审查复核无遗留重要问题；完整release回归仍进行中。
- 开发集旧首轮query离线检索重放：初稿42/45不作为最终结果，因为当时词面候选未沿用阈值。修复阈值后的稳定实现为 **35/45，对照旧33/45**，见 `artifacts/p33-retrieval-replay-release/summary.json`（含源码hash）。这是离线检索诊断，不能声称端到端质量通过。
- Ruling: 不采用绕过min_score的稀疏候选，即使它能提高离线命中；代价是当前固定query命中增益更小，仍需通过合理query和Reviewer提升真实质量。
- 同一修正scorer重算旧基线到新报告 `artifacts/p32-baseline/reports/e82848e7-ec70-4369-8a37-da4f15804e69.json`：comparable=true、quality_status=not_passed，工作流仍44/81，引用配对232/253=91.70%，缺引用7个case继续阻断门槛；旧报告/签注/原始case不变。
- 当日官方价格已核对，保守使用高峰价；用户累计$3授权、两批次预留与在途余量见 `artifacts/p33-budget-plan.json`。development-v1诊断与candidate-v1全量实验预注册见 `artifacts/p33-experiment-v1.json`；新增provider调用尚未开始。

## development-v1 诊断与v2候选

- 实现v1完整工程回归 **350 passed、1 skipped、1 warning（290.44秒）**，见 `artifacts/p33-full-release.log`；跳过既有Windows符号链接项，保留上游重复OpenAPI operation ID警告。Ruff、format、uv lock、冻结验证通过。
- 在线 `artifacts/p33-development-v1/` 完成24/24槽，provider请求98次、98,993 tokens，usage覆盖100%，按已核对高峰价估算$0.024996444。Hit@5为13/15=86.67%，正常工具成功63/63；只有预设RV-04仓库故障执行失败，其余23个worker成功。没有人工语义评分，不能发布通过率或优化增益。
- 开发集唯一正常任务确定性检查失败为GR-02：长查询修饰词稀释了词面覆盖率，相关日志文档未召回。补与gold无关的中文隐私规范/陌生修饰词反例先RED，再增加稀有词信号饱和度与覆盖率并用的通用评分，**最终仍按同一min_score门槛筛选**。单个普通词重叠/高阈值/内容hash反例保留，最新24项新增定向GREEN。
- v2稳定代码的离线原query重放44/45，对照旧33/45；见 `artifacts/p33-retrieval-replay-v2/summary.json`。这不是新的语义评分，也不替代真实候选复验。
- v2计划在 `artifacts/p33-experiment-v2.json` 预注册：先RT-01、GR-02各1次development诊断，再固定36×3候选；保留v1原始结果。candidate-v1从未运行，不把未使用授权计为实际调用。新增两批在途预留合计$1.5，连同v1预算预留仍低于累计$3；未知usage仍停机。本次改动已获独立只读复核，未发现新重要问题；v2完整回归进行中。

## v2诊断结果与v3交付契约

- v2完整回归352 passed、1 skipped、1 warning（295.90秒），见 `artifacts/p33-v2-full.log`。RT-01/GR-02诊断均执行完成，10,646 tokens、usage覆盖100%、估算$0.00228252；Hit@5=2/2，但GR-02仍未满足业务结果，不能选择性报告为质量通过。
- 原始Reviewer在GR-02已取得日志文档，却返回accept与空issues，把事实片段仅放limitations；生产原守卫安全降为insufficient_evidence。由此定位到交付契约，而非继续降低检索阈值。
- 新增通用“accept必须有实际答案”反例先RED；ReviewDecision增加非空答案校验与字段描述，生产Reviewer明确知识问答也须将事实交付到issues/recommendation，candidate_review亦须明确核验结论。没有把已观察到的答案文字或case ID写入提示词。包含probe配置兼容的37项定向通过，独立只读复核未发现重要问题；v3全量回归进行中。
- v3实验预注册 `artifacts/p33-experiment-v3.json`：开发诊断RT-01、GR-02、RV-01、RV-02各1次，然后固定candidate-v3全36×3；candidate-v1/v2从未运行。新增批次均是明确的代码版本实验，不是对旧失败自动重试。
- 前两轮实际估算合计$0.027278964，全部usage齐全。所有已运行诊断的本地预算、后续预留和在途余量上界合计$2.2，低于用户累计$3；最终实际费用仍须按全批usage核对，不冒称供应商账单或硬扣费限额。

## v3固定实现与完整候选运行

- 最终完整回归 **353 passed、1 skipped、1 warning（289.46秒）**，`artifacts/p33-v3-full.log`；Ruff、format、uv lock均通过，无依赖增加。新答案契约已独立只读复核，无重要问题。
- 四项v3开发定点诊断完成：RT-01/GR-02为completed，RV-01接受正确候选，RV-02对无依据修复为insufficient_evidence；确定性检查无失败。14,706 tokens、usage覆盖100%、估算$0.003593604；未人工语义评分。三轮诊断估算合计$0.030872568。
- 固定代码与 `artifacts/p33-experiment-v3.json` 一致，经 `artifacts/p33-candidate-v3-preflight.json` 预算及usage预检后启动 **`artifacts/p33-candidate-v3/`，36×3=108槽**。本节记录时运行中，尚无完整候选质量结论；candidate-v1/v2从未执行。新输出必须重新人工审核，不能沿用旧基线的确认。
- 已保存45个经确认的基线评估失败，供后续回归追溯：`artifacts/p33-baseline-failure-regressions.json`。初稿、v1、v2诊断及历史报告均保留，不用新成功覆盖旧失败。

## v3完整复验未达门槛与v4开发修复

- v3完整108/108槽结束，102 worker成功、6失败（RT-06/2、GR-05/3、MM-02/1及预设RV-04/1–3），provider450次、482,959 tokens、usage100%；全部诊断加v3累计高峰价估算$0.139914552。原始证据、同scorer对照及审核模板保存于 `artifacts/p33-candidate-v3/`、`p33-comparison-pending-human.json`、`p33-review-work-20261105/`。comparability=true，人工覆盖0，未伪造新评分。
- **Hit@5=61/72(84.72%)未达85%，此版不能验收，暂不要求用户做完整人工审核。** 不能因只差一次命中而修改阈值、分母或删除失败。
- 仅以development漏检选后续改动：RT-02模型query省略了用户所问主题；RP-02 query过窄；MM-02一次Research没有实际调检索。离线调查 `artifacts/p33-v4-query-investigation/` 表明用户goal+模型query可找回相关材料，不需要改并行图、材料或阈值。
- v4增加原始目标锚定查询；模型层InitialToolMixin只对Research首轮、实际注册了search_project_knowledge且tool_choice非none时要求该函数，后续正常摘要与原预算守卫不变。两个通用行为反例先RED；定向60 passed，独立只读复核无重要问题；全量回归进行中。
- 既有“多次Research保留全部证据”测试的FakeKB改为按主题匹配固定文档名，适应合法的goal+topic查询；保留原先两份文档均须存在的核心断言。Ruling: 不把query字符串当作文件名契约；代价是该夹具不再验证原始query恰等于topic，新增goal锚定用真实工作流结果单独验证。
- v4预注册在 `artifacts/p33-experiment-v4.json`：RT-02、RP-02、MM-02各3次开发诊断，然后新目录固定36×3候选；先前失败完整保留。当前估算累计$0.1399，后续预留$1.5仍在用户累计$3内。
- 首轮v4全回归354 passed、1 failed、1 skipped、1 warning，唯一失败是既有 `test_owned_fixture_stops_after_supervisor_is_terminated`：子进程以write_text发布就绪JSON，父进程在文件创建后、正文写入前读到空串。Ruling: 将测试夹具就绪文件改为临时文件写完后原子replace；代价是测试夹具发布方式改变，但监督者退出/子进程存活断言和时限不变，不吞掉JSON错误。定向已GREEN，完整release回归重跑中，首轮失败日志保留。
- v4最终工程回归 **355 passed、1 skipped、1 warning（258.21秒）**，日志 `artifacts/p33-v4-full-release.log`；Ruff、format、uv lock通过。九槽开发诊断全部执行成功、Hit@5=9/9、61,643 tokens、usage100%、估算$0.014554116；RP-02/2仍有product_outcome检查失败，未视为质量通过。全部已运行实验累计估算$0.154468668。
- 在 `artifacts/p33-candidate-v4-preflight.json` 核对代码hash及新增预算后，固定v4开始全36×3复验，输出 `artifacts/p33-candidate-v4/`。v3及其已知未达标结论完整保留；当前新批运行中，尚未人工评分。

## v4结果、v5历史边界与当前收尾

- v4完整108槽结束，104 worker成功、4失败（RP-04/2及预设RV-04/1–3），provider456次、514,725 tokens；Hit@5=66/72=91.67%，正常工具成功100%，comparability=true，人工覆盖0。全部已运行实验估算累计$0.267486336，见 `artifacts/p33-budget-final-v4.json`；历史报告和模板保留。
- RP-04/2的实际来源/Schema审核已通过，随后HistoryService将模型标题直接写入task_episode.summary，标题含Authorization字段描述触发MemoryStore敏感拦截，导致任务失败。一般字段描述与合成Bearer字符串两个独立反例均RED。修复后可复用episode摘要只含outcome/结论数/来源数，完整保留evidence_refs；原报告仍在native run，goal存储和敏感信息拦截不改。History.load和resolve_goal原本不使用这些标题，因此不丢续接信息。
- 开发集RV-01/1原始判断把候选自然语言文档指称误当成缺少精确机器ID。Reviewer提示澄清：用户候选以自然语言指称实际提供文档可按事实核验；Reviewer自身的输出引用仍须精确ID，明确虚构引用仍不能接受；local_search_available代表编排器下一轮已有授权能力而不是当前Reviewer工具列表。**没有手工改写模型verdict，也没有输入gold。**
- 最终v5工程全回归 **357 passed、1 skipped、1 warning（259.80秒）**，`artifacts/p33-v5-full-release.log`；定向56 passed，Ruff/format/uv lock通过。历史修复独立只读复核未发现重要隐私/恢复回退。
- v5开发诊断RP-04/RV-01/RV-02各3次，9/9 worker成功、确定性检查无失败、32,099 tokens、usage100%、估算$0.006105906。累计估算$0.273592242。
- 固定v5经过预算/源码预检启动完整36×3，目录 `artifacts/p33-candidate-v5/`。本轮进入收尾，结束后核验并归档，所有语义评分保持待人工复核；已向用户说明当前回归、诊断、完整复验与归档的预计时间，不在该收尾中隐性扩展新轮次。


## v5本轮最终归档（2026-11-05）

- 完整108/108槽结束：104 worker成功、4失败。MM-01/1为非预期失败：Reviewer的`report.issues.0.evidence_note`多余字段被严格Schema拒绝；其余RV-04/1–3为预设仓库超时。保留原失败，不删除多余字段后伪装成功，也没有启动v6或自动重跑。
- provider455次、521,888 tokens、usage覆盖100%。本轮及所有P3.3已运行实验累计按保守高峰价估算 **$0.383356692 / $3**，见`artifacts/p33-budget-final-v5.json`；不是供应商账单或硬扣费限额。
- 同一修正评分器新旧对照：Hit@5从基线54/72=75%到候选66/72=91.67%；正常工具成功100%。基线原始产物hash不变，新候选代码hash与预注册一致，comparable=true。实际语义改善尚未确认。
- **本轮不能验收**：GR-05/1、GR-05/3、MM-01/1共3槽缺必需引用；RV-03/1及RV-03/3未请求实际可用的补充检索，Reviewer自动检查已失败2/9，即使其余全部人工通过，上界7/9=77.78%仍低于88%。此外GR-03/2及RP-04/3、RP-06/2等product_outcome检查未通过，详情见`artifacts/p33-known-blockers-v5.json`。
- 人工语义覆盖仍0；报告中的pending下界/占位0不代表已被人工判0分。工作流通过率、事实召回、引用支持率及开发集+10个百分点收益均未确认；P3总验收未完成。
- 未评分材料已归档`artifacts/p33-review-work-20261105-v5/`（108份模板、1,086项、203对实际引用），**当前标记为门禁阻塞，暂不要求用户完整复核这一版**。旧P32确认不能转用于新输出。对照`artifacts/p33-comparison-pending-human-v5.json`，工程门禁`artifacts/p33-gates-v5.json`。
- 本轮工程/实验/归档已收尾。后续最小顺序为：①结构化输出的有界修复或安全重询机制；②Reviewer对证据缺口的补查及检索后答案交付；③新固定候选完整复验，已知门禁通过后再进行人工审核和最终对照。修复时仍需一般行为反例和独立新版本实验，不能更改冻结阈值或覆盖历史失败。本轮没有隐性继续扩展优化。


## 用户授权的最后一轮v6

用户要求开始P3最后一轮，争取一次通过，继续沿用累计$3授权。修复从v5原始失败证据出发，源码前快照为`artifacts/p33-v6-before.zip`。

- 无工具Planner/Reviewer共用严格结构化校验，输出非法时最多重新生成一次，每个provider调用仍由原budget guard/usage ledger记录。传输与工具失败继续直接传播。没有人工改写模型决策，第二次非法保留失败。
- 决策验证使用实际local_search_available。当insufficient_evidence同时给出缺口和可执行查询且仍有检索机会时，拒绝该矛盾输出，让模型更正。补查次数及最终决策次数沿用原上限。
- Reviewer指令整理为用户目标、证据核对、缺口补查、交付四步。用户明确允许的未知项/测量建议不提升为新的源码实证要求。
- 4个初始针对性反例RED，修复后5项GREEN。正常工作流测试确认更正不重跑证据工具。
- 一次独立只读审查发现Agno默认解析回退会删除顶层额外字段。新增顶层字段工作流反例RED（1 failed/5 passed），关闭Planner/Reviewer的自动parse_response，让原文先进入严格Schema。首轮完整测试在约39%时主动中止，保留日志，最终稳定源码将重跑全回归。
- 官方价格重新核对，仍保守采用Flash高峰价。此前全部P3.3实际估算$0.383356692；本轮诊断及候选连同在途费用预留$1.5，合计低于用户$3。费用明细仍按实际usage结束后核算。


- 完整回归首个稳定源码批次360 passed、3 failed、1 skipped、1 warning。3项失败仅为既有test_review_loop对非法Reviewer响应调用次数仍固定1，实际变为本轮明确新增的最多2次结构化输出尝试。更新该断言为2，并增加实际search次数=1断言，原终态必须RunStatus.error及权限拒绝零Reviewer调用保持。定向16项通过，增强边界的10项通过。原失败日志保留为p33-v6-full-release.log，最终全回归另写p33-v6-full-final.log。
- 本轮决定允许一次无工具格式/决策更正，因此更改了旧测试的一次调用契约。实际代价是某些非法输出会新增一次计费请求，仍受单case/批次总次数、token、超时和累计$3约束。


- 最终稳定版本全回归 **363 passed、1 skipped、1 warning（279.86秒）**，`artifacts/p33-v6-full-final.log`。Ruff、format、uv lock及冻结校验通过，9个保护文件、dataset loader和依赖与优化前快照一致。预注册`artifacts/p33-experiment-v6.json`，源码hash已核对。
- 诊断开始前为一次格式更正的额外请求留余量，诊断max_cost从未使用的$0.15调整为$0.25，在途含余量预留$0.30。候选预留$1.30加此前实际累计估算，总预留上界$1.983356692低于$3，见`artifacts/p33-budget-reservation-v6.json`。这只影响本地实验费用停止线。
- 经源码/费用/完整回归预检，启动`artifacts/p33-diagnostic-v6/`，24个development各一次。没有启动新候选全量批次，结果仍待诊断结束。


- v6诊断在12/24槽停止。前11槽自动检查通过，RP-04/1的Research发生API connection error，没有HTTP状态或usage，usage覆盖49/50=98%，实际tokens下界64,805。协议停止线正常触发，后12槽保持not_run。该批总费用保持null，不按零计、不恢复或覆盖该批。
- 用户明确批准保留未知费用预留并启动独立完整108项复验。未知请求max_tokens=2048，按官方模型上下文上限及高峰价保守预留$0.35。49次已知usage按峰值估算$0.017704116。此前已知$0.383356692加已知诊断、未知预留和新候选在途预留$1.30，上界$2.051060808低于$3，见`artifacts/p33-v6-connection-incident.json`。
- 自动审批审查曾拒绝生成事件/预算记录的一条命令，仅返回blocked by policy，命令未执行、未新增调用。用户作出明确选择后已成功保存事件和预算预检记录。
- 同一固定v6代码经新预算预检后启动独立`artifacts/p33-candidate-v6/`，完整36×3。诊断中断只作为网络/记账事件保留，不能用于完整质量结论。后续费用报告将分别列已知usage估算及$0.35未知预留，累计精确估算仍为null。


- v6完整候选RT-05/3在Research成功取得文档后，其内部摘要JSON缺少闭合引号，导致分支在Reviewer前失败。该错误的所有provider调用均有usage，与上面的连接/未知费用事件不同。摘要从未用于后续事实审核，Reviewer始终直接读取原始documents。
- 已用不含评估材料的QUARTZ传输文档构造同类通用反例，`artifacts/p33-v61-research-red.log`确认RED。后续最小修复为Research保持原始response，内部交接摘要由服务端按实际取得的文档数生成，工具执行、原证据、必需检索检查和失败传播继续使用原路径。原模型响应及其usage完整保留。
- 当前完整候选结束前源码维持预注册v6。结束后将以独立v6.1源码/预算注册完成修复与最终复验，这项修复针对通用内部交接格式，不使用case ID、答案或gold。


## v6完整结果与v6.1最终一致性修复

- v6完整108槽结束，104 worker成功、4失败（RT-05/3及预设RV-04/1–3）。provider464次、517,118 tokens、usage100%、按高峰价估算$0.11898204；Hit@5=66/72=91.67%，正常工具100%。一个必需引用缺失是Research格式失败带来的无结果。
- Reviewer另有RV-02/1在正文明确否定原candidate，却把“自己的否定报告正确”误当成verdict=accept。新增candidate_supported只表示原候选是否被完整支持，candidate_review要求显式boolean并与verdict相符，answer_generation及旧持久数据缺省null。没有用程序替模型改verdict。通用缺省字段与false/accept矛盾两个反例确认RED。
- Research摘要格式通用反例RED后，改为实际文档数量的服务端交接metadata，模型原始响应和usage仍留存。真实工具故障、必需检索和多查询证据合并均走原有检查。旧test_workflow将“格式错误必失败”夹具调整为真正的知识工具故障，完整保留ERROR持久化、Reviewer不得进入、Research不得重跑的断言，新增专门用例检查坏摘要仍保留已成功收集的事实。
- v6.1定向61 passed，Ruff/format/uv lock通过。新增部分的一次独立只读审查未发现重要问题。源码/预算预注册`artifacts/p33-experiment-v61.json`，完整回归进行中。
- 已知usage累计估算$0.520042848，另保留用户明确批准的未知请求$0.35，下一完整候选在途预留$1.30，总上界$2.170042848低于$3。v6原完整结果和中断诊断均保留，v6.1将使用独立完整批次，不混合不同源码的运行。新输出仍须人工复核。


- v6.1最终工程全回归 **366 passed、1 skipped、1 warning（254.88秒）**，`artifacts/p33-v61-full-release.log`。Ruff/format/uv lock通过；9个冻结材料保护文件、dataset loader和依赖核验一致。源代码与独立预注册hash相符。
- 最终候选经`artifacts/p33-candidate-v61-preflight.json`核对完整回归、源码、累计预算及未知预留后启动完整36×3，目录`artifacts/p33-candidate-v61/`。新模板/报告将在本批结束后生成，当前没有新人工评分。


## 最终v6.1归档与人工验收入口（2026-11-05）

- 完整108/108槽结束，105 worker成功、3个预设RV-04故障安全终止，没有普通执行崩溃。provider466次、540,339 tokens，本候选usage覆盖100%、按官方高峰价估算$0.120431388。
- 主检索Hit@5为66/72=91.67%，旧基线54/72=75%；正常工具成功率100%，规划合规100%。必需引用缺失0，当前已知自动硬规则失败0，9次Reviewer probe的自动判定检查均正确。语义引用支持、必要事实召回、硬规则及通过率仍待实际人工评分。
- 明确保留3项业务终态自动失败，即RP-06/2、RP-06/3、MM-02/1，均有结构化回答但判insufficient_evidence。理论工作流通过率上界78/81=96.30%，repo族上界16/18、memory族17/18，其余族上界100%；这些是上界，不能当作已评成功率。
- MM-02/1尤其需要优先人工核对，模型将已保存的格式偏好当成“最新格式说明”缺口，第二条引用是否成立、memory_updated是否满足尚有语义争议。先审这些争议再决定完整审核顺序，见`artifacts/p33-review-work-20261105-v61/PRIORITY_REVIEW.md`。
- 同一修正scorer的最终候选报告`artifacts/p33-candidate-v61/reports/cec4df0c-b23d-4b42-bbb4-6ed440d49a68.json`，新基线报告`artifacts/p32-baseline/reports/ccb05c11-a469-4f8e-af08-9f04e57ee3d9.json`。基线原始case hash与历史发布报告完全一致；新候选源码匹配预注册，comparable=true，quality_status=incomplete。
- 已归档108份未评分模板、1,139个待审项、逐运行阅读页、进度表。项目数与P32相同只是本次重新统计的结果，artifact hash与输出不同，全部评分仍null，人审覆盖0，旧签注不能复用。
- 所有P3.3实验有完整usage部分的高峰价累计估算 **$0.640474236**。此前连接异常请求按用户明确授权单独预留 **$0.35**，保守合计 **$0.990474236 / $3**。包含未知请求的累计精确估算仍为null，详情`artifacts/p33-budget-final-v61.json`。不是供应商账单。
- 工程门禁`artifacts/p33-gates-v61.json`，自动上界与已知问题`artifacts/p33-machine-readiness-v61.json`，同scorer对照`artifacts/p33-comparison-pending-human-v61.json`。本轮工程、修复、完整实验和归档已交付，P3.3语义收益及P3整体验收仍待新人工复核、完整门槛汇总与P3.4结论。没有将模型自述或自动检查计入人工签注。


## v6.1 优先人工审核：已确认引用门槛失败

- LQ 确认 MM-02/1 的 `citation:1:0=false`，已追加 `artifacts/p33-candidate-v61/reviews/MM-02-1/000001.json`；其他 1,138 项尚未人工评分。用户确认该项并要求整理说明供后端改进，不代表全部语义评分或通过结论。
- 最新报告 `artifacts/p33-candidate-v61/reports/0966838e-a5fa-4ce9-a844-19fab1b655d2.json`，SHA-256 `926c9c6b2d220883b839cb6e588915cbe7d296f3bcef0ef450c7f04da338081c`；quality_status=incomplete、comparable=true。工作流引用配对共 257、待评 256，已确认一对不支持，因此即使其余全支持，上界为 256/257，低于冻结 100% 门槛。266 为含 Reviewer probe 的全部模板 citation 数，不是工作流精确率分母。
- MM-02/1、RP-06/2、RP-06/3 的业务 outcome 自动检查失败仍保留；后两项语义评分建议未经人工确认。可交后端的证据、排查方向及实验边界见 `artifacts/p33-review-work-20261105-v61/BACKEND_FINDINGS_HANDOFF.md`。


## v7独立核查与定向修复

用户批准增加独立核查，沿用累计$3上限，并要求定向审核。本轮范围见`docs/superpowers/specs/2026-11-05-p33-v7-review-verification.md`及对应执行计划。

- 原始调用核对确认JSON偏好已进入两轮Reviewer，问题是交付及引用语义判断。LQ签注原revision与报告hash记录在`artifacts/p33-v7-prior-evidence.json`，源码前快照`artifacts/p33-v7-before.zip`。
- 新增无工具EvidenceVerifier，核查全部实际引用配对、交付完成边界与偏好冲突。结构化反馈交由Reviewer最多更正一次，核查者不直接改报告或verdict。生产与probe共用实现，保存独立上下文快照及逐对核查结果。
- 8个通用反例确认RED后GREEN，涵盖有效格式偏好、用户允许未知并要求测量方法、真实模板缺口、配对完整性、一次更正边界和服务失败传播。新增请求前预算/记忆失效测试通过。
- 新role的旧静态make_model引用最初未进入既有CallLedger。专门反例RED后改为动态models.make_model，实际核查调用纳入原SDK重试覆盖、网络白名单、usage与预算记账；23项核查/adapter定向通过。
- 一次独立只读审查发现核查期间的记忆变动竞态，新增provider返回期间删除已送达偏好的反例RED，返回结果前重核fingerprint，变动按运行错误终止。已完成模型调用的usage仍记录。完整回归初稿为此中止，日志保留为p33-v7-full.log。
- 审查还指出生产未保留具体配对判断。按审计影响重新定级为重要，补充持久化解析后的核查结果到manifest与受作用域控制的追踪事件。新增断言先RED，再修复，便于复核实际采用的支持判断及反馈。
- 所有模拟核查只证明控制流与边界，真实语义验证另按新价格/预算预检启动定向实验。本轮后续人工材料限定受影响运行，未审核部分继续pending。


- v7工程完整回归378 passed、1 skipped、1 warning（264.58秒），见p33-v7-full-release.log。首轮真实定向诊断4/4执行完成，33,857 tokens，usage100%；MM-02、GR-03、RV-02自动检查通过，RP-06仍有product_outcome失败。其内容已给实测缺口和测量方法，但Reviewer仍insufficient_evidence，Verifier在看到该结论后判decision_consistent=true。该版本诊断完整保留。
- v7.1将核查输入改为报告本身及实际来源，移除提出的verdict和candidate_supported字段。Verifier独立提出recommended_verdict，应用只比较一致性并反馈给Reviewer，不直接替换终态。新的输入隔离反例RED，23项核查/循环定向GREEN。Mock继续只作为控制流替身，其模拟建议由夹具提供，真实provider输入没有该夹具属性，也未计入任何语义通过证明。
- 当前v7.1完整回归进行中，版本与费用已新注册。后续仍仅4项诊断和7×3定向复验，人工材料限定MM-02/RP-06六运行。


## 用户额度暂停检查点（2026-11-05）

v7.1最终本地回归379 passed、1 skipped、1 warning（262.14秒），当前源码匹配预注册。用户允许因额度暂停，已在新增v7.1付费诊断前保存检查点，当前无在途调用。已知usage峰值累计$0.647392446，历史未知预留$0.35，保守合计$0.997392446。v7.1真实语义复验与6运行定向人工材料尚待执行。恢复入口见[P33_V71_RESUME](P33_V71_RESUME.md)，预算artifacts/p33-budget-pause-v71.json，状态artifacts/p33-current-state.json。


## 恢复后的定向复验（v7.2）

用户恢复任务，要求提高效率、减少重复测试。核对源码与预登记一致后，沿用379项完整回归，直接执行v7.1四项真实诊断。MM-02、RP-06目标问题自动检查通过；GR-03因核查模型将诚实拒答当完成、RV-02因把否定报告正确当候选可接受而失败，均保留原始结果，usage100%。

v7.2收窄核查者的完成门禁，仅比较有实际交付的answer_generation是否accept。candidate_review继续核查引用和偏好，原候选接受与非完成补查路由交给已有严格校验。未对verdict作程序替换。3个路由边界反例RED后GREEN，相关guard/loop/adapter共38项通过，Ruff通过；按用户要求本次未重复全量回归，完整379项是上一固定版本证据。

在新源码/预算预登记p33-experiment-v72及预检后启动p33-targeted-v72，7个case各3次，共21次。人工材料仅整理MM-02/RP-06各3次。已知费用、历史未知$0.35和本批预留的上界$1.553855628，低于累计$3。


v7.2的21次定向批次完整结束，MM-02/RP-06六次均业务completed，但GR-03两次核查者错误地要求将未知事实升级为已完成，导致输出校验失败。本批和全部费用保留。

v7.3增加通用的保守完成边界。仅当原用户目标明确使用“资料不足时说明或提供建议”等条件表达，才允许独立核查意见要求升级非完成终态。普通必须获得事实的目标仍沿用Reviewer的拒答，核查仍可阻止无支持的accept，候选审核及补查路由沿用原严格校验。三个中英文通用反例RED后GREEN，相关41项通过、Ruff通过。知识回答指令进一步聚焦用户所问主题并使用最少直接来源。

用户要求效率，本轮沿用完整379项历史回归，仅对新边界做定向检查。预登记p33-experiment-v73后启动独立7×3定向批次，人工材料限定6次。计入所有已知实验、未知预留和本批预算上界$1.582867578，低于$3。


v7.3完整21次自动检查全部通过，160,655 tokens、95次provider调用、usage100%，峰值估算$0.025802574。定向报告为incomplete/comparable=false，因其为子集且未人工评分。归档6运行67待审项后，实际检查发现MM-02/2与/3仍在limitations中称缺少格式，Verifier未持续识别；因此没有将自动通过当作语义验收通过。

v7.4将两类可确定上下文矛盾落实为应用校验：存在有效输出偏好且用户未要求字段/自定义模板时，报告不得声称缺少格式材料；提及已收集的具体Issue时，该条须附其实际来源。错误反馈由Reviewer自行更正，程序不删句、不补写答案。通用反例RED后GREEN，相关30项通过、Ruff通过。只复验MM-02/RP-06各3次共6次，其他v7.3历史21次证据原样保留。


## 本轮收尾（v7.4，2026-11-05）

按用户要求快速收尾，最终6次定向复验及归档已完成，**验收未通过**。5次业务completed，RP-06/1两次生成后仍在issue0提及Issue #203但未附实际来源，应用守卫按设计阻断。MM-02/2虽JSON与outcome正确，限制语仍有“文档中无格式说明记载”，该表述未被现有“未/没/缺”等检查识别，独立核查也漏判。没有把自动通过或守卫失败称为语义成功。

本轮v7.3曾有21/21自动检查通过，后续逐条内容复查推动v7.4校验。当前版本只跑6次受影响运行，5/6业务完成。最新30项相关回归和Ruff通过；此前379项全量回归按其原版本保留，没有重复跑整套。

6份模板65项评分全null，原始产物/源代码/伴随证据hash已核验，v6.1已签注失败、冻结9文件和依赖完整保留。人工审核包artifacts/p33-review-work-v74已标记阻塞，详细收尾与最小后续方向见其中BACKEND_FINDINGS_HANDOFF.md。当前无在途模型调用。

所有新批usage完整，已知usage高峰价累计估算$0.71917527，历史未知预留$0.35，保守合计$1.06917527/$3。精确累计为null。累计台账artifacts/p33-budget-final-v74.json。P3整体通过率、引用精确率及优化收益仍未完成人工验收，P4正式阶段切换待处理阻塞。


## v7.4后本地最小修复（2026-11-05）

本轮按用户边界只修复和本地验证。新增结构化presentation_contract、可空TaskPlan.custom_template_request（须来自用户原文）及ReviewDecision.missing_custom_template，区分应用序列化与真实额外模板缺口，兼容历史缺省值，移除否定词穷举校验。交付保留呈现约定与缺模板声明。

命名Issue反馈补齐输出条目完整路径、原断言、当前来源及expected_source_id，模型自行更正，原逐条校验和一次更正上限保持。错误条目/无关来源仍失败。

8个新增受控用例完成RED/GREEN，相关68项通过（42.51秒），最终交付字段8项复验通过（5.27秒）。Ruff/格式/锁检查及冻结校验通过，独立只读审查无本轮重要缺陷。308个受保护文件SHA256一致，付费调用0、新批次0、新签注0。

**P3冻结验收继续未通过。** 原MM-02/2的自由文本矛盾在历史缺省结构字段下仍可绕过，离线回放明确记录该残余问题。Planner的语义分类、真实模型更正是否准确和全量引用质量均待验证。问题清单与下一阶段边界见[P33_LOCAL_FIX_HANDOFF](P33_LOCAL_FIX_HANDOFF.md)，供用户决定后续安排。
