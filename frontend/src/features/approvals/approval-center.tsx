"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import { resourceError, useResourceBoundary } from "@/hooks/use-resource-boundary";
import {
  cancelGovernanceAction,
  decideGovernanceApproval,
  getGovernanceAudit,
  listGovernanceActions,
  reconcileGovernanceAction,
  resumeGovernanceAction,
  revokeGovernanceApproval,
} from "@/services/m5-governance";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { projectPermissions } from "@/types/identity";
import { GovernanceSnapshot } from "./governance-snapshot";

type View = "actions" | "approvals";

export function ApprovalCenter() {
  const identity = useIdentity();
  const projectId = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find(
    (item) => item.project_id === projectId,
  );
  const access = identity.data
    ? projectPermissions(identity.data, projectId)
    : null;
  const canRead = Boolean(
    project &&
    access?.read &&
    access.role !== "READER" &&
    identity.data?.capabilities.governance_backend,
  );
  if (identity.isPending) return <p role="status">正在读取治理权限…</p>;
  if (identity.isError)
    return <p role="alert">{resourceError(identity.error)}</p>;
  if (!project || !canRead)
    return <p role="alert">当前部署或角色没有治理访问权限</p>;
  return (
    <ScopedGovernance
      key={`${identity.data.tenant_id}:${identity.data.user_id}:${projectId}:${project.role}`}
      userId={identity.data.user_id}
      projectId={projectId!}
      projects={identity.data.projects}
      role={project.role}
      canDecide={Boolean(access?.approve)}
    />
  );
}

function ScopedGovernance({
  userId,
  projectId,
  projects,
  role,
  canDecide,
}: {
  userId: string;
  projectId: string;
  projects: { project_id: string; role: string }[];
  role: string;
  canDecide: boolean;
}) {
  const client = useQueryClient();
  const boundary = useResourceBoundary(userId, projectId, "governance");
  const [view, setView] = useState<View>("actions");
  const [state, setState] = useState("");
  const [offset, setOffset] = useState(0);
  const [selectedId, setSelectedId] = useState("");
  const [issueNumber, setIssueNumber] = useState("");
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const pending = boundary.busy;
  const operationError = boundary.operationError;
  const key = scopedQueryKey(
    userId,
    projectId,
    "governance",
    view,
    state,
    offset,
  );
  const list = useQuery({
    queryKey: key,
    enabled: !boundary.accessError,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try { return await listGovernanceActions(
        projectId,
        {
          approvals: view === "approvals",
          state: state || undefined,
          limit: 20,
          offset,
        },
        signal,
      ); } catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const page = list.isError || boundary.accessError ? undefined : list.data;
  const selected =
    page?.items.find((action) => action.action_id === selectedId) ??
    page?.items[0];
  const audit = useQuery({
    queryKey: scopedQueryKey(
      userId,
      projectId,
      "governance-audit",
      selected?.action_id ?? "",
      0,
    ),
    enabled: Boolean(selected) && !boundary.accessError,
    retry: false,
    queryFn: async ({ signal }) => {
      try { return await getGovernanceAudit(selected!.action_id, 0, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });

  const cancel = boundary.cancel;
  useEffect(() => () => cancel(), [cancel, selected?.action_id, view, state, offset]);

  useEffect(() => {
    return () => {
      const prefix = scopedQueryKey(userId, projectId, "governance-audit");
      void client.cancelQueries({ queryKey: prefix });
      client.removeQueries({ queryKey: prefix });
    };
  }, [client, projectId, userId]);

  async function operate(
    kind: "approve" | "reject" | "revoke" | "resume" | "cancel" | "reconcile",
  ) {
    if (!selected || pending) return;
    const updated = await boundary.run((signal) =>
        kind === "approve" || kind === "reject"
          ? decideGovernanceApproval(
              selected,
              kind === "approve" ? "APPROVED" : "REJECTED",
              projectId,
              signal,
            )
          : kind === "revoke"
            ? revokeGovernanceApproval(selected, projectId, signal)
            : kind === "resume"
              ? resumeGovernanceAction(selected, projectId, signal)
              : kind === "cancel"
                ? cancelGovernanceAction(selected, projectId, signal)
                : reconcileGovernanceAction(
                    selected,
                    projectId,
                    issueNumber ? Number(issueNumber) : undefined,
                    signal,
                  ));
    if (updated) {
      await client.invalidateQueries({
          queryKey: scopedQueryKey(
            userId,
            projectId,
            "governance-audit",
            selected.action_id,
          ),
        });
    }
  }

  const inputValid =
    !issueNumber ||
    (/^[1-9]\d*$/.test(issueNumber) &&
      Number.isSafeInteger(Number(issueNumber)));
  const isOwner = selected?.requester_id === userId;
  const prepared = selected?.operation.state === "PREPARED" && selected.operation.dispatch_count === 0;
  const unexpired = Boolean(selected && new Date(selected.expires_at).getTime() > now);
  const canApprove = Boolean(
    selected &&
    canDecide &&
    !isOwner &&
    prepared && unexpired &&
    selected.state === "PENDING_APPROVAL" &&
    selected.approval.decision === "PENDING",
  );
  const canRevoke = Boolean(
    selected &&
    isOwner &&
    prepared &&
    ["PENDING_APPROVAL", "APPROVED"].includes(selected.state) &&
    selected.operation.dispatch_count === 0,
  );
  const canAdvance = Boolean(
    selected &&
    isOwner &&
    unexpired && selected.approval.decision === "APPROVED" &&
    selected.state === "APPROVED" &&
    prepared,
  );
  const canCancel = Boolean(
    selected &&
    isOwner &&
    prepared &&
    ["PENDING_APPROVAL", "APPROVED"].includes(selected.state) &&
    selected.operation.dispatch_count === 0,
  );
  const canReconcile = Boolean(
    selected &&
    (isOwner || role === "ADMIN") &&
    ["DISPATCHING", "UNKNOWN"].includes(selected.state),
  );

  return (
    <div className="page-stack governance-center">
      <div className="page-heading-row">
        <div>
          <h1 className="page-title">审批中心</h1>
          <p className="page-description">
            {projectId} · 固定快照、审批版本与 Issue 核对
          </p>
        </div>
        <button
          className="button"
          disabled={list.isFetching}
          onClick={() => void list.refetch()}
        >
          刷新治理账本
        </button>
      </div>
      <div className="governance-filter-row">
        <label>
          项目
          <select
            className="workspace-select"
            aria-label="治理项目"
            value={projectId}
            onChange={(event) => {
              useWorkspaceStore.getState().selectProject(event.target.value);
              window.history.pushState(
                null,
                "",
                `/approvals?${new URLSearchParams({ project: event.target.value })}`,
              );
            }}
          >
            {projects.map((item) => (
              <option key={item.project_id} value={item.project_id}>
                {item.project_id}
              </option>
            ))}
          </select>
        </label>
        <div className="governance-view-control">
          <span>查看范围</span>
          <div className="governance-view-tabs" role="tablist" aria-label="治理列表">
          <button
            className={view === "actions" ? "button button-primary" : "button"}
            role="tab"
            aria-selected={view === "actions"}
            onClick={() => {
              setView("actions");
              setOffset(0);
              setSelectedId("");
            }}
          >
            全部动作
          </button>
          <button
            className={
              view === "approvals" ? "button button-primary" : "button"
            }
            role="tab"
            aria-selected={view === "approvals"}
            onClick={() => {
              setView("approvals");
              setOffset(0);
              setSelectedId("");
            }}
          >
            待我审批
          </button>
          </div>
        </div>
        <label>
          动作状态
          <select
            className="workspace-select"
            aria-label="治理动作状态"
            value={state}
            onChange={(event) => {
              setState(event.target.value);
              setOffset(0);
              setSelectedId("");
            }}
          >
            <option value="">全部状态</option>
            {[
              "PENDING_APPROVAL",
              "APPROVED",
              "DISPATCHING",
              "UNKNOWN",
              "SUCCEEDED",
              "FAILED",
              "REJECTED",
              "REVOKED",
              "EXPIRED",
              "CANCELLED",
            ].map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
        </label>
      </div>
      {list.isError && (
        <p className="workspace-alert" role="alert">
          {resourceError(list.error)}
          <button className="text-link" onClick={() => void list.refetch()}>
            重试
          </button>
        </p>
      )}
      {boundary.accessError && <p className="workspace-alert" role="alert">
        {boundary.accessError}
        <button className="text-link" onClick={() => void boundary.retryAccess((signal) => listGovernanceActions(projectId, {}, signal))}>重新检查权限</button>
      </p>}
      {operationError && (
        <p className="workspace-alert" role="alert">
          {operationError}
        </p>
      )}
      {!list.isError && !boundary.accessError && <section className="approval-layout panel governance-layout" data-empty={!selected}>
        {!selected ? (
          <div className="governance-empty-state">
            {list.isPending ? <p role="status">正在读取账本…</p> : <>
              <div className="governance-empty-icon"><ShieldCheck size={24} aria-hidden="true" /></div>
              <h2>{state ? "没有匹配的治理动作" : view === "approvals" ? "暂无待你审批的动作" : "暂无治理动作"}</h2>
              <p>{state ? "可调整上方状态筛选，查看其他治理动作。" : view === "approvals" ? "当前项目没有需要你审批的动作。" : "从 Agent 工作台的报告提交治理提案后，可在这里查看快照与审批进度。"}</p>
            </>}
          </div>
        ) : <>
        <div className="approval-list-column">
          <div className="approval-list-header">
            <span>{view === "approvals" ? "待我审批" : "治理动作"}</span>
            <span>{page?.total ?? "—"}</span>
          </div>
          <div className="approval-list-items">
          {page?.items.map((action) => (
            <button
              key={action.action_id}
              className={`approval-list-item ${selected?.action_id === action.action_id ? "approval-item-selected" : ""}`}
              onClick={() => setSelectedId(action.action_id)}
            >
              <span className="approval-status-dot" />
              <span className="approval-item-copy">
                <span className="approval-item-title">
                  {action.payload.title}
                </span>
                <span className="approval-item-meta">
                  {action.payload.repository} · {action.state}
                </span>
              </span>
              <span className="approval-item-version">
                v{action.approval.version}
              </span>
            </button>
          ))}
          </div>
          {page && (
            <div className="governance-pagination">
              <button
                className="text-link"
                disabled={!offset || list.isFetching}
                onClick={() => {
                  setOffset(Math.max(0, offset - page.limit));
                  setSelectedId("");
                }}
              >
                上一页
              </button>
              <span>
                {page.total} 条 · 第 {Math.floor(offset / page.limit) + 1} 页
              </span>
              <button
                className="text-link"
                disabled={offset + page.limit >= page.total || list.isFetching}
                onClick={() => {
                  setOffset(offset + page.limit);
                  setSelectedId("");
                }}
              >
                下一页
              </button>
            </div>
          )}
        </div>
        <div className="approval-detail-column">
            <>
              <GovernanceSnapshot action={selected} />
              {view === "approvals" && canApprove && (
                <div className="approval-actions">
                  <button
                    className="button button-reject"
                    disabled={pending}
                    onClick={() => void operate("reject")}
                  >
                    拒绝
                  </button>
                  <button
                    className="button button-approve"
                    disabled={pending}
                    onClick={() => void operate("approve")}
                  >
                    批准
                  </button>
                </div>
              )}
              {canRevoke && (
                <button
                  className="button"
                  disabled={pending}
                  onClick={() => void operate("revoke")}
                >
                  撤销许可
                </button>
              )}
              {canAdvance && (
                <button
                  className="button button-primary"
                  disabled={pending}
                  onClick={() => void operate("resume")}
                >
                  继续派发
                </button>
              )}
              {canCancel && (
                <button
                  className="button button-reject"
                  disabled={pending}
                  onClick={() => void operate("cancel")}
                >
                  取消动作
                </button>
              )}
              {canReconcile && (
                <div className="resource-action-row">
                  <label className="form-label">
                    已知 Issue 编号（可选）
                    <input
                      className="workspace-input"
                      inputMode="numeric"
                      value={issueNumber}
                      onChange={(event) => setIssueNumber(event.target.value)}
                    />
                  </label>
                  <button
                    className="button"
                    disabled={pending || !inputValid}
                    onClick={() => void operate("reconcile")}
                  >
                    只读核对
                  </button>
                </div>
              )}
              <section className="settings-section">
                <h3 className="panel-title">动作审计</h3>
                {audit.isPending && <p>正在读取审计记录…</p>}
                {audit.isError && (
                  <p role="alert">{resourceError(audit.error)}</p>
                )}
                {audit.data?.items.map((entry) => (
                  <article className="memory-row" key={entry.audit_id}>
                    <strong>{entry.event_type}</strong>
                    <span>{entry.actor_id}</span>
                    <span>
                      {new Date(entry.created_at).toLocaleString("zh-CN")}
                    </span>
                    <pre>{JSON.stringify(entry.detail, null, 2)}</pre>
                  </article>
                ))}
              </section>
            </>
        </div>
        </>}
      </section>}
    </div>
  );
}
