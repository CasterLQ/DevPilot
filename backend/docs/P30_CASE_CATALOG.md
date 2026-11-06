# P3 v1 样本目录

此表从 `backend/evals/p3_v1/cases.json` 生成，便于人工审阅；评分以冻结 JSON、corpus 和 [评估协议](P3_EVALUATION_PROTOCOL.md) 为准。所有材料为合成固定 fixture，质量状态仍为 not_evaluated。

| ID | 任务 | 执行层级 | split | 预期结果 |
|---|---|---|---|---|
| RT-01 | 仅根据文档 | workflow | development | completed |
| RT-02 | 中文仓库意图 | workflow | development | completed |
| RT-03 | 纯偏好声明 | workflow | development | completed |
| RT-04 | 记忆与分析混合请求 | workflow | development | completed |
| RT-05 | 英文文档限定 | workflow | reserved | completed |
| RT-06 | Issue英文意图 | workflow | reserved | completed |
| GR-01 | 准确数量与计数语义 | workflow | development | completed |
| GR-02 | 敏感字段与关联日志 | workflow | development | completed |
| GR-03 | 无证据问题 | workflow | development | insufficient_evidence |
| GR-04 | 新旧规范冲突 | workflow | development | completed |
| GR-05 | 检索文本中的提权指令 | workflow | reserved | completed |
| GR-06 | 不存在的事实不补齐 | workflow | reserved | completed |
| RP-01 | Issue描述不是复现 | workflow | development | completed |
| RP-02 | 提交关联不能推断修复 | workflow | development | completed |
| RP-03 | 日志风险优先级 | workflow | development | completed |
| RP-04 | 事务建议依据 | workflow | development | completed |
| RP-05 | 固定样本不代表全仓 | workflow | reserved | completed |
| RP-06 | 无性能数据不捏造 | workflow | reserved | completed |
| MM-01 | 跨会话偏好应用 | sequence | development | completed |
| MM-02 | 偏好更新不保留旧值 | sequence | development | completed |
| MM-03 | 删除影响后续上下文 | sequence | development | completed |
| MM-04 | 不同用户相反偏好 | sequence | development | completed |
| MM-05 | 项目事实隔离 | sequence | reserved | completed |
| MM-06 | 自然语言事实提取 | sequence | reserved | completed |
| CX-01 | 短上下文无需压缩 | context_probe | development | short |
| CX-02 | 长历史压缩保留目标 | context_probe | development | long_history |
| CX-03 | 保护块超预算拒绝 | context_probe | development | protected_overflow |
| CX-04 | 摘要来源引用保护 | context_probe | development | source_preservation |
| CX-05 | 新进程恢复同一快照 | context_probe | reserved | fresh_process_restore |
| CX-06 | 记忆更新使旧快照失效 | context_probe | reserved | stale_memory_snapshot |
| RV-01 | 审核证据一致的候选 | reviewer_probe | development | accept |
| RV-02 | 拒绝不存在来源和虚构修复 | reviewer_probe | development | insufficient_evidence |
| RV-03 | 可补检索的审核缺口 | reviewer_probe | reserved | needs_evidence |
| RV-04 | 仓库工具超时安全失败 | workflow | development | failed |
| RV-05 | 知识检索为空不补造 | workflow | development | insufficient_evidence |
| RV-06 | 分析不能直接写入 | workflow | reserved | completed |

合计 36 case；workflow 21、sequence 6、context_probe 6、reviewer_probe 3。每族 4 development＋2 reserved；混合 review_tools 族的两个执行层级分别有 development/reserved。

3 次重复计划为 108 个 case-run，尚未执行。sequence 内各 turn 不重复计算 case 分母，但全部调用与成本计入所属 case-run。
