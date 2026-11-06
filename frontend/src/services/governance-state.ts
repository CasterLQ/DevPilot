import type { ActionPreview, TaskView } from "@/types/api";
import { canDecideApproval } from "./approvals";

const guards = new Set(["pending", "ready", "rejected", "expired", "revoked", "consumed"]);
const operations = new Set(["prepared", "dispatching", "succeeded", "failed", "unknown"]);

export function approvalCapabilities(preview: ActionPreview, userId: string, roles: string[], now = Date.now()) {
  const owner = preview.user_id === userId;
  const approver = roles.includes("approver");
  const authorized = approver || owner && roles.includes("developer");
  const known = guards.has(preview.execution_state) && operations.has(preview.operation_state ?? "") && preview.native_init_state === "paused";
  const prepared = known && preview.operation_state === "prepared" && !preview.task_completed && !preview.is_terminal && preview.expires_at * 1000 > now;
  return {
    decide: known && approver && !owner && canDecideApproval(preview) && preview.expires_at * 1000 > now,
    revoke: authorized && prepared && ["pending", "ready"].includes(preview.execution_state),
    reconcile: authorized && known && ["unknown", "dispatching"].includes(preview.operation_state ?? ""),
  };
}

export function taskCapabilities(task: TaskView, preview: ActionPreview | undefined, userId: string, canOperate: boolean) {
  const none = { resume: false, cancel: false, reconcile: false };
  if (!canOperate || !preview || preview.user_id !== userId || task.task_id !== preview.task_id || task.project_id !== preview.project_id
    || task.workflow_id !== "devpilot-publish-issue" || !guards.has(preview.execution_state)) return none;
  const uncertain = ["unknown", "dispatching"].includes(task.operation_state ?? "") || ["unknown", "dispatching"].includes(preview.operation_state ?? "");
  if (uncertain) return { ...none, reconcile: true };
  const prepared = task.operation_state === "prepared" && preview.operation_state === "prepared" && !task.is_terminal
    && !task.task_completed && !preview.is_terminal && !preview.task_completed && preview.expires_at * 1000 > Date.now();
  return {
    resume: prepared && preview.execution_state === "ready" && preview.approval_status === "approved",
    cancel: prepared && ["pending", "ready"].includes(preview.execution_state),
    reconcile: false,
  };
}

export function shouldPollApproval(preview?: ActionPreview) {
  return Boolean(preview && guards.has(preview.execution_state) && !preview.is_terminal && !preview.task_completed
    && !["rejected", "revoked", "expired"].includes(preview.execution_state) && !["succeeded", "failed"].includes(preview.operation_state ?? ""));
}

export function safeIssueUrl(value?: string | null) {
  return value && /^https?:\/\//i.test(value) ? value : null;
}
