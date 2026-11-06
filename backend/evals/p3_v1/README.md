# DevPilot P3 固定基准 v1

36 个合成研发 case；24 development、12 reserved。reserved 可见，不是盲测。27 个工作流/序列 case、6 个上下文 probe、3 个审核 probe 分开统计。

- `cases.json`：输入步骤、主体、材料集合、预期 route/outcome、gold claims、禁止断言和规则。
- `corpus.json`：固定内容和独立人工标注；claims 仅评估者可读，不传入被测模型。
- `protocol.json`：执行边界、重复、预算、阈值、元数据、允许操作/工具/故障类型。
- `rubric.json`：0/1/2 语义判定与硬规则定义。
- `schema.json`：静态数据结构；manifest 保存上述文件和本 README 的 SHA256。

从 backend 执行：`uv run --locked python scripts/validate_p3_dataset.py`。

该命令只读校验文件，不调用 Agent、模型、MCP 或 GitHub，不产出真实质量分。P3.0 完成时仍为 `quality_status=not_evaluated`；运行器和评分机制由 P3.1 实现。

详细指标与不可变更规则见 [评估协议](../../docs/P3_EVALUATION_PROTOCOL.md)。当前真实模型尚未评测，不能把材料校验通过称为 Agent 成功率。
