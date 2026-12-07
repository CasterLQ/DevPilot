import { apiJson } from "@/services/api-client";
import { ApiError } from "@/types/api";
import {
  GovernanceActionPageSchema,
  GovernanceActionSchema,
  GovernanceAuditPageSchema,
  type GovernanceAction,
} from "@/types/m5-governance";

const base = "/api/proxy/v1/governance";

function verifyProject(action: GovernanceAction, projectId: string) {
  if (action.project_id !== projectId)
    throw new ApiError(409, "治理动作与当前项目不一致");
  return action;
}

export async function listGovernanceActions(
  projectId: string,
  options: {
    approvals?: boolean;
    sourceTaskId?: string;
    state?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
) {
  const query = new URLSearchParams({
    project_id: projectId,
    limit: String(options.limit ?? 20),
    offset: String(options.offset ?? 0),
  });
  if (options.sourceTaskId) query.set("source_task_id", options.sourceTaskId);
  if (options.state) query.set("state", options.state);
  const route = options.approvals ? "approvals" : "actions";
  const page = GovernanceActionPageSchema.parse(
    await apiJson<unknown>(`${base}/${route}?${query}`, { signal }),
  );
  if (page.items.some((action) => action.project_id !== projectId))
    throw new ApiError(409, "治理列表项目作用域不一致");
  return page;
}

export async function getGovernanceAction(
  actionId: string,
  projectId: string,
  signal?: AbortSignal,
) {
  const action = GovernanceActionSchema.parse(
    await apiJson<unknown>(`${base}/actions/${encodeURIComponent(actionId)}`, {
      signal,
    }),
  );
  return verifyProject(action, projectId);
}

export async function getGovernanceAudit(
  actionId: string,
  offset: number,
  signal?: AbortSignal,
) {
  return GovernanceAuditPageSchema.parse(
    await apiJson<unknown>(
      `${base}/actions/${encodeURIComponent(actionId)}/audit?${new URLSearchParams({ limit: "20", offset: String(offset) })}`,
      { signal },
    ),
  );
}

export async function createGovernanceAction(
  sourceTaskId: string,
  projectId: string,
  key: string,
  signal?: AbortSignal,
) {
  const action = GovernanceActionSchema.parse(
    await apiJson<unknown>(`${base}/actions`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify({ source_task_id: sourceTaskId }),
      signal,
    }),
  );
  if (action.source_task_id !== sourceTaskId)
    throw new ApiError(409, "返回治理动作与分析报告不一致");
  return verifyProject(action, projectId);
}

async function actionPost(
  actionId: string,
  route: string,
  body: unknown,
  projectId: string,
  signal?: AbortSignal,
) {
  const action = GovernanceActionSchema.parse(
    await apiJson<unknown>(
      `${base}/actions/${encodeURIComponent(actionId)}/${route}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal,
      },
    ),
  );
  return verifyProject(action, projectId);
}

export async function decideGovernanceApproval(
  action: GovernanceAction,
  decision: "APPROVED" | "REJECTED",
  projectId: string,
  signal?: AbortSignal,
) {
  const updated = GovernanceActionSchema.parse(
    await apiJson<unknown>(
      `${base}/approvals/${encodeURIComponent(action.approval.approval_id)}/decision`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_version: action.approval.version,
          expected_hash: action.content_hash,
          decision,
        }),
        signal,
      },
    ),
  );
  return verifyProject(updated, projectId);
}

export async function revokeGovernanceApproval(
  action: GovernanceAction,
  projectId: string,
  signal?: AbortSignal,
) {
  const updated = GovernanceActionSchema.parse(
    await apiJson<unknown>(
      `${base}/approvals/${encodeURIComponent(action.approval.approval_id)}/revoke`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          expected_version: action.approval.version,
          expected_hash: action.content_hash,
        }),
        signal,
      },
    ),
  );
  return verifyProject(updated, projectId);
}

export const resumeGovernanceAction = (
  action: GovernanceAction,
  projectId: string,
  signal?: AbortSignal,
) => actionPost(action.action_id, "resume", {}, projectId, signal);
export const cancelGovernanceAction = (
  action: GovernanceAction,
  projectId: string,
  signal?: AbortSignal,
) => actionPost(action.action_id, "cancel", {}, projectId, signal);
export const reconcileGovernanceAction = (
  action: GovernanceAction,
  projectId: string,
  issueNumber?: number,
  signal?: AbortSignal,
) =>
  actionPost(
    action.action_id,
    "reconcile",
    issueNumber ? { issue_number: issueNumber } : {},
    projectId,
    signal,
  );

export function safeGovernanceIssueUrl(action: GovernanceAction) {
  try {
    const issue = action.operation.issue_url;
    const repository = action.payload.repository.split("/");
    const target = new URL(issue ?? "");
    if (
      target.protocol !== "https:" ||
      target.hostname !== "github.com" ||
      repository.length !== 2
    )
      return null;
    return target.pathname ===
      `/${repository[0]}/${repository[1]}/issues/${action.operation.issue_number}`
      ? target.href
      : null;
  } catch {
    return null;
  }
}
