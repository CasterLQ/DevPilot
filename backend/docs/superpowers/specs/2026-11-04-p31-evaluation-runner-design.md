# P3.1 评估运行器与评分产物设计

用户已授权执行 P3.1；范围以冻结的 [P3 协议](../../P3_EVALUATION_PROTOCOL.md) 为准，不重新选择技术方向或要求重复批准。

## 方案与边界

采用仓库内 Python 评估模块、逐 case 子进程和文件证据。复用 build_workflow、MemoryService、ContextManager 和 role_agent Reviewer；不另造 Agent 框架。纯脚本拼接结果不能证明真实框架路径；在线 GitHub 会引入浮动数据与副作用，因此不采用。36 个冻结 case 不变，默认 Mock 工程冒烟；真实模式保留显式入口，P3.2 才执行。

每次 batch 新建目录，case/repetition 独立 SQLite、向量索引、workspace。父进程先写完整计划，再按冻结顺序运行；worker 增量保存调用/状态，超时杀停子进程树并保留中间证据，不自动重试/覆盖。初始化失败标 infrastructure_invalid，任务开始后的异常/超时保留为 failed；未执行为 not_run，均不得从计划分母消失。无隐式跨 batch 恢复或重复消费。

runtime 输入只投影 subject、steps、available source 内容、故障/场景配置；不带 expected、claims、relevant_sources、rubric。普通检索使用真实本地 embedding，保留干扰文档、top-5 来源及稳定 ID 到实际 evidence_id 的映射。仓库以明确 fixture snapshot 交给已有只读 MCP；故障在只读边界注入；隔离项目配置不含远端仓库和写令牌。

调用记录覆盖 Planner、Research、Reviewer、MemoryCapture/Search、ContextSummary 和 ToolCompression。Mock 的本地 invoke 与真实 HTTP transport 分开计数；记录无密钥的实际消息/输出、role、开始/结束、provider 返回 model/usage，缺失记 null。在线 SDK 重试显式设为 0（记录该实验配置）；同 batch provider attempts/token 累计到预算则停止。计数守卫拒绝后的调用不冒充 transport attempt。费用没有已核对价格时为 null。embedding 使用本地缓存，记录实际模型文件 hash；没有 hash 不允许发布可复现质量成绩。

context 探针记录压缩前后估计/保护块/引用；恢复探针另起进程 rebuild；stale 探针真实更新 MemoryStore 后拒绝旧快照。Reviewer 探针使用生产构造器、相同 prompt/schema/hash，仅用户输入添加固定 candidate，不生成另一份候选；Mock verdict 只作工程观察。

## 评分与产物

不可覆盖的 batch 计划、case-run 原始证据、调用日志、结果与 hash 清单；人工评分模板与提交记录另外写入。每条人工项必须有值、引文/定位和理由、签注身份；评分绑定准确的 case artifact hash。缺项或旧 artifact 的评分不能生效；重复提交不覆盖，产生新 revision。

确定性规则与人工语义/断言支持判断分开。evaluation_pass 不等于 task_completed；任一硬失败则 false，待评分则 null。Mock 始终不具备质量资格。汇总分 cohort/family/split，固定计划分母、人工覆盖、引用支持、claim recall、Hit@5、正常/故障工具、调用/usage 覆盖、延迟和费用；失败/超时保留，空事实集合为 null。真实全量 3 次重复、元数据齐全且全部评分完成后，才可判断质量 gates；子集只能是诊断结果。

## 验收

测试数据投影、篡改、评分缺失/伪签/错 artifact、失败/超时/中断、预算与无写入边界；Mock 跑全 36 case 一次验证编排，不宣称语义通过。相关后端回归、静态/锁检查、文档与 P3.0 hash 验证；记录已有缺口和待 P3.2 的真实成本/质量证据。前端及业务 API 不改。
