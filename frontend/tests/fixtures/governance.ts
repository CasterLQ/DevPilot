// Mirrors the public P4.2 preview. This report and all identifiers are synthetic.
export function actionPreview(fields: Record<string, unknown> = {}) {
  return {
    action_id: "action-1", task_id: "task-1", user_id: "alice", project_id: "project-1",
    version: 2, action_version: 1, operation_id: "operation-1", approval_id: "approval-1",
    payload: {
      repository: "test-org/demo", title: "Retry policy", body: "Add bounded retries.",
      evidence: ["knowledge:project-1:guide:v1"], risk: "Creates one Issue.",
    },
    content_hash: "8b6c1f26ccf808b1b37e483ed942344ed36e752e011f8a6994d8ca6493258dc0",
    expires_at: 1893456000, native_init_state: "paused", approval_status: "pending",
    execution_state: "pending", approver_id: null, status: "PAUSED",
    lifecycle: "waiting_approval", is_terminal: false, kind: "github_issue",
    task_completed: false, outcome: null, native_status: "PAUSED", reason_code: null,
    operation_state: "prepared", issue_number: null, issue_url: null, late_cancel: false,
    ...fields,
  };
}

export function governedTask(fields: Record<string, unknown> = {}) {
  return {
    task_id: "task-1", run_id: "run-1", session_id: "session-1", project_id: "project-1",
    workflow_id: "devpilot-publish-issue", status: "ERROR", lifecycle: "failed",
    task_completed: false, outcome: "failed", reason_code: "approval_rejected",
    operation_state: "prepared", native_status: "PAUSED", is_terminal: true,
    content: null, events: [], ...fields,
  };
}
