function record(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? value as Record<string, unknown> : {};
}

export function reportMarkdown(content: Record<string, unknown>) {
  if (typeof content.markdown === "string" && content.markdown.trim()) return content.markdown;
  const sections: string[] = [];
  if (typeof content.goal === "string") sections.push(`## ${content.goal}`);
  for (const key of ["message", "summary", "recommendation"]) if (typeof content[key] === "string") sections.push(content[key]);
  if (Array.isArray(content.issues)) for (const value of content.issues) {
    const issue = record(value);
    sections.push(`### ${String(issue.title ?? "问题")}`);
    for (const key of ["description", "reason", "recommendation"]) if (typeof issue[key] === "string") sections.push(issue[key]);
    if (Array.isArray(issue.evidence)) sections.push(`来源：${issue.evidence.map(String).join("、")}`);
  }
  return sections.length ? sections.join("\n\n") : "后端已返回结构化结果，请展开查看。";
}
