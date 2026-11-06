import type { TaskView } from "@/types/api";
export function sourceTask(fields: Partial<TaskView> = {}): TaskView {
  return {
    task_id: "source-1", run_id: "source-run", session_id: "source-session", project_id: "project-1",
    workflow_id: "devpilot-analysis", status: "COMPLETED", lifecycle: "completed", task_completed: true,
    outcome: "completed", is_terminal: true, events: [],
    content: { outcome: "completed", task_completed: true, repository_mode: "github", repository: "test-org/demo",
      issues: [{ title: "Retry policy", recommendation: "Add bounded retries.", evidence: ["knowledge:project-1:guide:v1"] }],
      evidence_catalog: { "knowledge:project-1:guide:v1": {} }, documents: [], commits: [],
    }, ...fields,
  };
}
