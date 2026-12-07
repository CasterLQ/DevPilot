import type { z } from "zod";
import type { ActionPreviewSchema, ApprovalPageSchema, TaskPageSchema, TaskSummarySchema } from "./schemas";
import type { ControlIdentity } from "./identity";

export type ProjectAccess = { project_id: string; roles: string[] };
export type CurrentIdentity = ControlIdentity & { projects: (ControlIdentity["projects"][number] & ProjectAccess)[] };

export type TaskEvent = {
  event_id: string;
  task_id: string;
  run_id: string;
  timestamp: string;
  event_type: string;
  stage?: string;
  status?: string;
  duration_ms?: number;
  sequence?: number;
  attempt?: number;
  attempt_no?: number;
  workflow_id?: string;
  estimated_tokens?: number;
  delta?: string;
  chunk_index?: number;
  is_final?: boolean;
  usage?: Record<string, unknown> | null;
  source_refs?: unknown[];
  actor?: Record<string, unknown> | null;
  result?: unknown;
  summary?: Record<string, unknown>;
  [key: string]: unknown;
};

export type TaskView = {
  task_id: string;
  run_id: string;
  session_id: string;
  project_id: string;
  status: string;
  outcome: string | null;
  task_completed: boolean;
  content: Record<string, unknown> | null;
  events: TaskEvent[];
  lifecycle?: string | null;
  native_status?: string | null;
  is_terminal?: boolean;
  reason_code?: string | null;
  operation_state?: string | null;
  issue_number?: number | null;
  issue_url?: string | null;
  late_cancel?: boolean;
  cursor?: string | null;
  sequence?: number | null;
  last_sequence?: number | null;
  workflow_id?: string | null;
  kind?: string;
  action_id?: string | null;
  approval_id?: string | null;
  operation_id?: string | null;
  attempt?: number | null;
  attempt_no?: number | null;
  [key: string]: unknown;
};

export type ActionPreview = z.infer<typeof ActionPreviewSchema>;
export type ApprovalPage = z.infer<typeof ApprovalPageSchema>;
export type TaskSummary = z.infer<typeof TaskSummarySchema>;
export type TaskPage = z.infer<typeof TaskPageSchema>;

export type TaskLifecycle = "pending" | "running" | "completed" | "failed" | "cancelled" | "paused"
  | "waiting_approval" | "recovering" | "cancel_requested" | "reconciliation_required";
export type ApprovalExecutionState = "pending" | "ready" | "rejected" | "expired" | "revoked" | "consumed";
export type TaskFilters = {
  session_id?: string;
  q?: string;
  lifecycle?: TaskLifecycle | import("./control-task").ControlTask["lifecycle"];
  workflow_id?: string;
  started_from?: number;
  started_before?: number;
  limit?: number;
  offset?: number;
};
export type ApprovalFilters = { execution_state?: ApprovalExecutionState; limit?: number; offset?: number };

export type CancelResponse = {
  cancel_result: string;
  task: TaskView;
  [key: string]: unknown;
};

export type ReconcileResult =
  | { kind: "task"; task: TaskView }
  | { kind: "approval_preview"; preview: ActionPreview };

export type TaskResult = TaskView;

export class ApiError extends Error {
  constructor(public readonly status: number, message: string, public readonly retryAfterMs?: number, public readonly code?: string) {
    super(message);
    this.name = "ApiError";
  }
}

export function userMessageForStatus(status: number) {
  if (status === 401) return "登录已过期，请重新登录";
  if (status === 403) return "当前账号没有执行此操作的权限";
  if (status === 404) return "任务或资源不存在，或当前账号无权访问";
  if (status === 409) return "状态已变化，请刷新后重试";
  if (status === 413) return "请求内容过大";
  if (status === 422) return "输入内容不符合要求";
  if (status === 429) return "请求过于频繁，请稍后重试";
  if (status >= 500) return "后端暂时无法处理请求";
  return "请求未成功";
}
