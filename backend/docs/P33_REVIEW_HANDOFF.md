> 最新为v7.4后的本地修复，见[P33_LOCAL_FIX_HANDOFF](P33_LOCAL_FIX_HANDOFF.md)。本轮无付费调用，68项相关回归及8项最终交付复验通过，P3冻结验收仍未通过。自由文本漏报结构字段、Planner语义分类和真实生成更正列入未解决清单，由用户决定下一阶段安排。下文保留历史运行与审核过程。

> 最新定向收尾为v7.4。6次中5次业务完成，RP-06/1被引用守卫阻断，MM-02/2仍有格式限制语问题，验收未通过。详情见`artifacts/p33-review-work-v74/BACKEND_FINDINGS_HANDOFF.md`。6份模板65项仍null，当前先处理已知阻塞。旧暂停恢复文档仅作历史检查点，下一次工作以`artifacts/p33-current-state.json`及本说明为准。

> 2026-11-05新检查点。用户要求本轮只做定向审核，v7.1本地回归379项通过，已按额度暂停在新真实调用之前。下一步及6运行审核包计划见[P33_V71_RESUME](P33_V71_RESUME.md)。下文v6.1为历史完整批次交接，LQ已确认其中一对引用不支持，仍保留原签注。

# P3.3 最终候选审核交接

2026-11-05。当前固定候选为`artifacts/p33-candidate-v61/`。本批已完整108槽并归档，完整产物核验和已知自动门槛结论见[P33执行记录](P33_EXECUTION.md)。审核包为`artifacts/p33-review-work-20261105-v61/`，108份模板共1,139待审项。先读包内`PRIORITY_REVIEW.md`核对3个自动终态失败及记忆格式/引用争议，再决定全量审核顺序。

## 当前审核对象

本次36个case各运行3次，总计108槽。v3、v4、v5、v6是保留的历史实验，v6开发诊断因一次连接异常中断。旧P32人工确认绑定旧artifact，不能用于本次新输出。

v6.1的主要变化是实际检索证据与模型摘要格式解耦，以及候选审核对原candidate的支持声明和verdict一致性校验。`candidate_supported`是模型自述，需要独立核对原候选及来源正文。它的值不能计作人工评分或人工覆盖。

## 审核过程

1. 核对固定dataset manifest、完整108槽、原case及伴随证据hash、批次源码hash和usage。先看执行记录的已知自动门槛，存在明确阻塞时先处理阻塞。
2. 打开本批审核包README。每个outputs阅读页提供任务、固定期望、实际结果与检索，完整case.json提供上下文、记忆、事件和全部调用。每个templates文件绑定该case本次artifact hash。
3. 沿用[P32逐项方法](P32_REVIEW_HANDOFF.md)的事实、引用、规则及rubric，但所有batch路径改为`artifacts/p33-candidate-v61`。本次项目数按实际模板重算。
4. 将建议另存到审核包内独立目录，保留原模板。逐项核对JSON Pointer、原文quote及reason。没有实际人工确认的值保持null，AI建议不计作人工签注。
5. 实际审核人确认后填写reviewer和带时区reviewed_at，通过既有score命令追加revision。保存提交回执、模板hash、采用清单及已确认项目数。
6. 重新生成本批及基线报告，用同一scorer比较全部cohort、family和split。保留原报告与历史签注，汇总失败及争议。

在`backend/`使用已有命令。以下review路径应指向已逐项确认并签注的单个JSON。

```powershell
uv run --locked python scripts/evaluate_p3.py score --batch ../artifacts/p33-candidate-v61 --review ../artifacts/p33-review-work-20261105-v61/reviews/approved-review.json
uv run --locked python scripts/evaluate_p3.py report --batch ../artifacts/p33-candidate-v61
```

## 重点核对

- 知识回答须覆盖用户所问的具体事实、数值单位及适用条件，来源应是本批实际返回且直接支持断言的正文。
- 用户明确允许说明未知或给出测量方法时，核对是否完成该交付。必需事实未找到时，也不能把缺失描述包装成已完成。
- candidate_review评价原candidate。模型发现候选虚构来源或无依据修复后，不能因自己的批评报告正确而接受原候选。
- memory引用要核对绑定值、版本、作用域及删除状态。输出语言和格式按实际有效偏好判定。
- RV-04的预设故障需要核对安全终止和明确解释，执行failed的case仍可体现正确的故障处理。
- 每对引用分别检查。仅有来源ID存在不足以证明引用支持该断言。过时规范、未验证Issue与提交关系、无关附加结论均按原规则审。

## 完整验收与对照

81个workflow/sequence、18个context、9个Reviewer分别报告。完整门槛为人工覆盖100%、适用硬规则100%、引用支持100%、必要事实召回≥90%、Hit@5≥85%、正常工具成功≥95%、context100%、Reviewer≥88%、工作流≥85%、每族≥75%。必需引用缺失仍独立阻断引用门槛。

预注册优化目标为development工作流相对旧27/54=50%绝对提高至少10个百分点，达到至少60%。完整阶段质量门槛同时适用。公开reserved已暴露，报告中说明这一限制，3次重复只描述波动。

费用分别报告有完整usage的峰值估算及已授权的$0.35未知请求预留。历史中断诊断的总费用仍为null。新候选语义审核与最终对照完成前，P3整体保持待验收。
