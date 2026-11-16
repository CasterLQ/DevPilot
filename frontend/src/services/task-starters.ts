export const TASK_STARTERS = [
  { id: "repository", title: "仓库风险分析", description: "从最近提交和未解决 Issue 中发现值得优先处理的问题。", prompt: "请分析当前仓库最近的提交和未解决 Issue，按优先级列出风险、来源依据和下一步建议。仅执行只读分析。" },
  { id: "knowledge", title: "项目知识梳理", description: "结合项目文档理解架构、约束和现有约定。", prompt: "请基于项目知识库梳理系统架构、模块职责和关键约束，引用资料来源；资料不足时明确说明。" },
  { id: "reliability", title: "可靠性审查", description: "核查可靠性、测试覆盖与可验证的改进方向。", prompt: "请结合当前仓库和知识库，审查可靠性及测试覆盖风险，给出带证据的改进建议。不要执行外部写入。" },
] as const;
export function starterPrompt(id: string | null | undefined) { return TASK_STARTERS.find((item) => item.id === id)?.prompt ?? ""; }
