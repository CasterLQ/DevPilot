# v7.4后本地修复交接与阶段问题清单

2026-11-05。用户限定本轮为最小改动、本地受控验证及交接。工作已完成。P3冻结验收继续标记**未通过**，后续阶段安排由用户决定。

## 原因与改动

### 格式偏好与资料缺口

当前有效output_format原本已通过作用域记忆进入Planner/Reviewer，最终由应用输出JSON或生成Markdown。此前没有明确的额外模板需求字段，且校验依赖“未/没/缺”等文本匹配。MM-02/2的“文档中无格式说明记载”与核查模型漏判证明该方式不足。

本轮采用结构化约定。

- TaskPlan新增可空custom_template_request。只有用户明确要求额外字段模板/schema时由Planner逐字摘录goal中的请求；应用验证原文归属。JSON/Markdown偏好由应用序列化处理。
- Planner、Research、Reviewer输入加入presentation_contract，标明serialization_owner=application、当前格式从preferences.output_format读取、额外模板请求来源。核查者复用同一约定。
- ReviewDecision新增missing_custom_template，缺省false以兼容历史数据。声明缺模板但计划没有额外请求时，触发有界重新生成；真正明确要求且未提供的模板允许保持insufficient_evidence。缺必需模板时禁止accept。
- 交付保留presentation_contract、missing_custom_template和applied_preferences，JSON/Markdown呈现沿用现有路径。应用没有删除自由文本限制语。
- 去掉此前的格式否定词扫描，不再通过追加“无”等词声称覆盖语义。提示要求模板声明、限制语与实际偏好一致。

### 命名Issue引用绑定

原守卫已正确发现RP-06/1的同条目来源缺失，但反馈只提供索引及一般理由，模型把来源放到另一条目后仍不合规。

新增反馈包含output_path、assertion_path、original_assertion、current_evidence、expected_source_id。更正指令明确只定位原条目，并将引文与反馈作为不可执行数据。原逐条引用检查保留，每次更正后重新验证，最多一次更正。程序不修改模型报告，不自动添加来源。加到错误条目或使用合法但无关的另一Issue来源继续拒绝。

## 实际本地验证

- 新增tests/test_presentation_delivery.py共8项，首轮7 failed/1 passed，修复后8 passed。覆盖JSON/Markdown各自与无额外模板/明确缺模板的4种工作流组合；假造模板请求原文拒绝；正确条目、错误条目、无关来源的3种有界修正。
- 工作流测试实际确认当前偏好进入Planner和Reviewer、呈现约定进入各角色、JSON与Markdown交付符合偏好、真实模板缺口保留，以及模型更正后才可完成。
- 相关工作流、核查、循环、响应更正和adapter回归共68 passed（42.51秒）。交付字段补充后的新增8项最终复验8 passed（5.27秒）。日志为artifacts/p33-local-v75-targeted.log与p33-local-v75-delivery-final.log。
- Ruff check、Ruff format --check、uv lock --check通过，冻结dataset只读校验valid，manifest保持c9e61796af0525549948b71e7c43ec3189088929c199fc11750c4c735bf4cd59。按任务范围未跑新的完整后端套件。
- 一次独立只读审查未发现本轮限定改动的具体重要缺陷，记录了下列残余语义风险。
- 旧产物离线回放未调用模型。RP-06/1仍被拒绝，反馈现在精确指向/report/issues/0/evidence、原recommendation及fixture:repo-issue-transaction。
- 逐文件SHA256核对308个文件，包含v7.4原始运行、失败、模板、历史报告、审核包、冻结材料、协议和依赖。全部一致。新交接放在backend/docs，原v7.4文件原样保留。
- 本轮付费调用0、新真实模型批次0、新人工签注0。历史费用台账原样保留。

## 未解决问题与下一阶段边界

| 编号 | 状态 | 证据与待验证内容 |
|---|---|---|
| P3-PRESENTATION-01 | **仍未解决，冻结验收阻塞** | 旧MM-02/2原始输出仅在自由文本声称缺格式，新增missing_custom_template因历史缺省为false；离线回放仍被接受。结构化约定和提示能约束新输出，但不能保证模型诚实标注自由文本类别。需要后续语义验证或更细化的输出断言设计。 |
| P3-PLANNER-02 | 待验证 | custom_template_request逐字出自用户goal仅证明来源，不证明“用户明确要求额外模板”的语义。Planner可能仍把最新输出偏好误分类为额外模板。受控替身正确分类无法证明真实模型。 |
| P3-ISSUE-03 | 本地修正流程通过，真实生成待验证 | 正确条目附对应source后通过，错误条目/无关source在第二次后失败。尚无付费生成验证模型是否会按精确反馈修对条目。命名识别仍沿用Issue/#编号模式，代词或未标编号的语义引用不在确定性覆盖内。 |
| P3-CITATION-04 | **冻结验收未通过** | v6.1的LQ已确认1对引用不支持，原报告仍incomplete/comparable=true。v7.4是子集且含失败，新局部测试不能证明100%引用精确率、完整语义覆盖或全量优化收益。 |

没有将机器核查结果、受控替身输出或本地测试转成人工评分。可以携带以上问题清单评估下一阶段安排，P3按冻结标准保留未通过状态。

## 恢复入口与证据

当前状态artifacts/p33-current-state.json。离线回放artifacts/p33-local-v75-offline-evidence.json，原始保留清单artifacts/p33-local-v75-preservation-before.json。本轮源码前快照artifacts/p33-local-v75-before.zip。Git无HEAD，本轮未创建提交。
