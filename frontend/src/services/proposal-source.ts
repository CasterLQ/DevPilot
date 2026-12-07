import { z } from "zod";
import type { TaskView } from "@/types/api";

const ReportSchema = z.object({
  outcome: z.literal("completed"), repository_mode: z.literal("github"), repository: z.string().min(1),
  issues: z.array(z.unknown()).min(1), evidence_catalog: z.record(z.string(), z.unknown()).default({}),
  documents: z.array(z.record(z.string(), z.unknown())).default([]), commits: z.array(z.record(z.string(), z.unknown())).default([]),
});
const IssueSchema = z.object({ title: z.string().min(1), recommendation: z.string().min(1), evidence: z.array(z.string().min(1)).min(1) });

export function getProposalSource(task: TaskView, projectId: string) {
  const nativeAnalysis = task.status === "SUCCEEDED" && task.lifecycle === "SUCCEEDED"
    && (!task.workflow_id || ["analysis", "devpilot-analysis"].includes(task.workflow_id));
  const legacyAnalysis = task.workflow_id === "devpilot-analysis" && task.status === "COMPLETED"
    && (!task.lifecycle || task.lifecycle === "completed");
  if (task.project_id !== projectId || !nativeAnalysis && !legacyAnalysis
    || !task.task_completed || task.outcome !== "completed") return null;
  const report = ReportSchema.safeParse(task.content);
  if (!report.success) return null;
  const issue = IssueSchema.safeParse(report.data.issues[0]);
  if (!issue.success) return null;
  const allowed = new Set(Object.keys(report.data.evidence_catalog));
  for (const document of [...report.data.documents, ...report.data.commits]) {
    for (const key of ["source", "evidence_id", "url"]) if (typeof document[key] === "string") allowed.add(document[key]);
  }
  for (const event of task.events) {
    if (event.event_type === "tool_completed") for (const ref of event.source_refs ?? []) if (typeof ref === "string") allowed.add(ref);
  }
  if (!issue.data.evidence.every((ref) => allowed.has(ref))) return null;
  return { repository: report.data.repository, ...issue.data };
}
