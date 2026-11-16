# 新架构规划审查记录

日期：2026-11-16。范围：设计、迁移映射、M0–M2详细路线与M3–M7阶段门禁；不是产品代码审查或运行验收。

## 独立可实施性审查

依 brainstorming 技能的 builder check，交给一个未继承本轮对话的只读工程审查者，阅读三份规划文件，只报告会显著改变实施方案的重要未决问题。

审查识别一项问题：设计要求运行中失联标记LOST，但路线中“租约过期接管”未明确只适用于尚未执行的job，且Java generation与Python租约代次命名混合。这会导致重复模型执行或接收过期结果。

已在设计第7/8节和路线Task 2/5修订：

- Java分配业务执行授权generation；引擎分配worker lease_epoch。
- 仅ACCEPTED/QUEUED、尚未开始执行的job允许更换worker执行同一execution。
- RUNNING租约过期通过条件更新进入LOST，不能自动重跑模型；显式重跑创建新attempt。
- finish、LOST和取消通过条件更新确定先后；旧worker不能提交成功或长期记忆，已发生usage保留。
- 为同execution不同message_id、同execution不同payload、旧worker迟到和ACK后未开始即退出安排测试。

该问题属于可依据现有安全边界作出的工程选择，已自行解决，无需追加用户需求。审查者其余关注点未提出会显著改变规划的重要问题。这不是已实现正确性的证明。

## 作者自检

- 用户确定的RabbitMQ、旧版保存、新分支直接建设已落实到范围与仓库动作。
- 文件映射覆盖当前Python执行/业务、前端BFF与SQLite会话、部署及历史评估资产。
- 独立区分分析任务、执行attempt、审批提案、外部operation；UNKNOWN不盲重发。
- Java/Python不共写同一业务表；MySQL与MQ使用Outbox/inbox，SSE依赖持久事件。
- 明确本机无Docker、Agno MySQL未实连、LanceDB版本化并发需预检；不能把新架构目标写成已通过结果。
- 新版数据默认新建，不自动导入历史或沿用旧审批；公网旧版未变更。

## 本轮验证记录

- 保存前常见令牌/私钥/URL明文凭据模式检查：475个Git发布候选文件中无匹配；新添旧版说明后提交96个变更文件。
- 旧版暂存检查：`git diff --cached --check`退出0，无敏感路径进入暂存；未重跑旧版完整测试/构建。
- `git push --atomic origin main refs/tags/legacy/python-architecture-20261116`成功，远端main及标签解引用均为`53ce8a841c6187434c627ef75acfd55c0d3b1d55`。
- 本机实际工具：Java21.0.11、Maven3.9.16、Agno3.1.12；MySQLDb可导入并检查签名，不等于MySQL集成通过。
- 规划提交前检查31个Markdown本地链接，全部目标存在；两段跨语言JSON示例可解析且基础版本/attempt字段合法；`git diff --check`退出0；相对旧版的已跟踪差异仅有文档。以上不是完整JSON Schema或产品集成测试。
- 规划提交与新分支推送后再核对远端hash和工作区状态；最终提交标识以本轮交付说明为准。

阶段状态：规划完成可供审阅；M0–M7产品实施均未开始。
