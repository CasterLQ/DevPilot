import { apiJson } from "./api-client";
import { ApiError, type ActionPreview, type ApprovalFilters, type ApprovalPage } from "@/types/api";
import { ActionPreviewSchema, ApprovalPageSchema } from "@/types/schemas";

type PreviewScope = Pick<ActionPreview, "project_id"> & Partial<Pick<ActionPreview,
  "action_id" | "approval_id" | "task_id" | "user_id" | "source_task_id"
>>;

export function parseActionPreview(value: unknown, scope: PreviewScope): ActionPreview {
  const preview = ActionPreviewSchema.parse(value);
  if (Object.entries(scope).some(([field, expected]) => preview[field] !== expected)) {
    throw new ApiError(409, "审批对象作用域不一致，请重新读取");
  }
  return preview;
}

async function requestPreview(path: string, scope: PreviewScope, init?: RequestInit) {
  return parseActionPreview(await apiJson<unknown>(`/api/proxy/devpilot/${path}`, init), scope);
}

export async function listApprovals(projectId: string, filters: ApprovalFilters = {}, signal?: AbortSignal): Promise<ApprovalPage> {
  const query = new URLSearchParams({ project_id: projectId, limit: String(filters.limit ?? 20), offset: String(filters.offset ?? 0) });
  if (filters.execution_state !== undefined) query.set("execution_state", filters.execution_state);
  const page = ApprovalPageSchema.parse(await apiJson<unknown>(`/api/proxy/devpilot/approvals?${query}`, { signal }));
  if (page.approvals.some((preview) => preview.project_id !== projectId)) {
    throw new ApiError(409, "审批列表项目作用域不一致，请重新读取");
  }
  return page;
}

export async function findSourceProposal(sourceTaskId: string, scope: { userId: string; projectId: string }, signal?: AbortSignal): Promise<ActionPreview | null> {
  let offset = 0;
  let expectedTotal: number | undefined;
  const seen = new Set<string>();
  do {
    const page = await listApprovals(scope.projectId, { limit: 100, offset }, signal);
    if (page.offset !== offset || (expectedTotal !== undefined && page.total !== expectedTotal)) {
      throw new ApiError(409, "审批记录范围发生变化，请重新核对");
    }
    expectedTotal = page.total;
    if (page.approvals.length !== Math.min(page.limit, Math.max(0, page.total - offset)) || page.approvals.some((preview) => seen.has(preview.action_id))) {
      throw new ApiError(409, "审批记录分页发生变化，请重新核对");
    }
    for (const preview of page.approvals) seen.add(preview.action_id);
    const owned = page.approvals.filter((preview) => preview.user_id === scope.userId);
    if (owned.some((preview) => !preview.source_task_id)) throw new ApiError(409, "提案来源无法核对，请到审批中心检查");
    const match = owned.find((preview) => preview.source_task_id === sourceTaskId);
    if (match) return match;
    if (offset + page.approvals.length >= page.total) return null;
    offset += page.limit;
  } while (offset < 10_000);
  throw new ApiError(409, "审批记录较多，请先到审批中心核对已有提案");
}

export function proposeAction(sourceTaskId: string, intentKey: string, scope: { projectId: string; userId: string }, signal?: AbortSignal) {
  return requestPreview("actions", { project_id: scope.projectId, user_id: scope.userId, source_task_id: sourceTaskId }, {
    method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": intentKey },
    body: JSON.stringify({ source_task_id: sourceTaskId }), signal,
  });
}

export function getAction(actionId: string, projectId: string, signal?: AbortSignal) {
  return requestPreview(`actions/${encodeURIComponent(actionId)}`, { project_id: projectId, action_id: actionId }, { signal });
}

export function getApproval(approvalId: string, projectId: string, signal?: AbortSignal) {
  return requestPreview(`approvals/${encodeURIComponent(approvalId)}`, { project_id: projectId, approval_id: approvalId }, { signal });
}

export function decideApproval(approvalId: string, decision: "approve" | "reject", expectedVersion: number, projectId: string, signal?: AbortSignal) {
  return requestPreview(`approvals/${encodeURIComponent(approvalId)}/decision`, { project_id: projectId, approval_id: approvalId }, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision, expected_version: expectedVersion }), signal,
  });
}

export function revokeApproval(approvalId: string, expectedVersion: number, projectId: string, signal?: AbortSignal) {
  return requestPreview(`approvals/${encodeURIComponent(approvalId)}/revoke`, { project_id: projectId, approval_id: approvalId }, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ expected_version: expectedVersion }), signal,
  });
}

// This is a UI gate. The backend remains authoritative for roles, ownership and expiry.
export function canDecideApproval(preview: ActionPreview) {
  return preview.execution_state === "pending" && preview.approval_status.toLowerCase() === "pending"
    && preview.native_init_state === "paused" && preview.native_status === "PAUSED"
    && preview.lifecycle === "waiting_approval" && preview.operation_state === "prepared"
    && !preview.is_terminal && !preview.task_completed && preview.outcome === null
    && preview.reason_code === null && preview.expires_at * 1000 > Date.now();
}
