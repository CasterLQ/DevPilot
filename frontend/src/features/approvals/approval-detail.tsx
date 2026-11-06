"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { decideApproval, getApproval, parseActionPreview, revokeApproval } from "@/services/approvals";
import { reconcileTask } from "@/services/tasks";
import { approvalCapabilities, shouldPollApproval } from "@/services/governance-state";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { ApiError, type ActionPreview } from "@/types/api";
import { ProposalSnapshot } from "@/features/workspace/proposal-snapshot";
import { GovernedTaskPanel } from "@/features/tasks/governed-task-panel";

type Operation = { kind: "approve" | "reject" | "revoke" | "reconcile"; version: number; controller: AbortController };

export function ApprovalDetail({ approvalId, userId, projectId, roles, onAccessDenied }: { approvalId: string; userId: string; projectId: string; roles: string[]; onAccessDenied: (message: string) => void }) {
  const client = useQueryClient();
  const active = useRef(false);
  const pending = useRef<AbortController | null>(null);
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => { active.current = true; return () => { active.current = false; pending.current?.abort(); }; }, []);
  const key = scopedQueryKey(userId, projectId, "approval", approvalId);
  const detail = useQuery<ActionPreview>({
    queryKey: key, retry: false, refetchOnWindowFocus: false,
    refetchInterval: (query) => !query.state.error && shouldPollApproval(query.state.data) ? 5000 : false,
    queryFn: async ({ signal }) => {
      try { return await getApproval(approvalId, projectId, signal); }
      catch (error) { if (active.current && error instanceof ApiError && [401, 403, 404].includes(error.status)) onAccessDenied(error.message); throw error; }
    },
  });
  const current = !detail.isError ? detail.data : undefined;
  const expiry = current?.expires_at;
  useEffect(() => {
    if (!expiry) return;
    const timer = setTimeout(() => setClock(Date.now()), Math.max(0, Math.min(expiry * 1000 - Date.now() + 1, 2_147_483_647)));
    return () => clearTimeout(timer);
  }, [expiry]);
  const ownerDeveloper = current?.user_id === userId && roles.includes("developer");
  const capability = current ? approvalCapabilities(current, userId, roles, clock) : { decide: false, revoke: false, reconcile: false };
  const mutation = useMutation({
    retry: false,
    mutationFn: async ({ kind, version, controller }: Operation) => {
      const unregister = useWorkspaceStore.getState().registerStream(controller);
      try {
        if (!current) throw new ApiError(409, "审批详情已变化，请重新读取");
        let updated;
        if (kind === "approve" || kind === "reject") updated = await decideApproval(approvalId, kind, version, projectId, controller.signal);
        else if (kind === "revoke") updated = await revokeApproval(approvalId, version, projectId, controller.signal);
        else {
          const result = await reconcileTask(current.task_id, projectId, undefined, controller.signal);
          if (result.kind === "approval_preview") updated = result.preview;
          else if (current.user_id === userId) updated = await getApproval(approvalId, projectId, controller.signal);
          else throw new ApiError(409, "核对授权视图已变化，请重新读取");
        }
        return parseActionPreview(updated, { project_id: projectId, approval_id: approvalId, action_id: current.action_id, task_id: current.task_id, user_id: current.user_id });
      } finally { unregister(); }
    },
    onSuccess: async (updated, input) => {
      if (!active.current || input.controller.signal.aborted) return;
      client.setQueryData(key, updated);
      await client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "approvals") });
      await client.invalidateQueries({ queryKey: key });
    },
    onError: async (error, input) => {
      if (!active.current || input.controller.signal.aborted) return;
      if (error instanceof ApiError && [401, 403, 404].includes(error.status)) { onAccessDenied(error.message); return; }
      await Promise.all([client.invalidateQueries({ queryKey: key }), client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "approvals") })]);
    },
    onSettled: (_data, _error, input) => { if (pending.current === input.controller) pending.current = null; },
  });
  function operate(kind: Operation["kind"]) {
    if (!current || pending.current || mutation.isPending || detail.isFetching) return;
    const allowed = kind === "approve" || kind === "reject" ? capability.decide : capability[kind];
    if (!allowed) return;
    const controller = new AbortController(); pending.current = controller;
    mutation.mutate({ kind, version: current.version, controller });
  }
  if (detail.isPending) return <p className="resource-state" role="status">正在读取固定审批快照…</p>;
  if (!current) return <div className="workspace-alert workspace-alert-error" role="alert">{detail.error instanceof ApiError ? detail.error.message : "审批详情暂时不可用"}<button className="text-link" type="button" onClick={() => void detail.refetch()}>刷新审批详情</button></div>;
  return <div className="approval-detail-content">
    <div className="approval-detail-header"><h2 className="panel-title">{current.payload.title}</h2><button type="button" className="text-link" onClick={() => void detail.refetch()} disabled={detail.isFetching}>刷新审批详情</button></div>
    <ProposalSnapshot preview={current} />
    {current.user_id === userId && roles.includes("approver") && current.execution_state === "pending" && <p className="inspector-empty">申请人不能审批自己的提案</p>}
    {current.expires_at * 1000 <= clock && ["pending", "ready"].includes(current.execution_state) && <p className="workspace-alert">审批期限已过，请核对最新状态</p>}
    <div className="approval-actions">
      {capability.decide && <><button className="button button-reject" type="button" disabled={mutation.isPending || detail.isFetching} onClick={() => operate("reject")}>拒绝</button><button className="button button-approve" type="button" disabled={mutation.isPending || detail.isFetching} onClick={() => operate("approve")}>批准</button></>}
      {capability.revoke && <button className="button" type="button" disabled={mutation.isPending || detail.isFetching} onClick={() => operate("revoke")}>撤销审批</button>}
      {capability.reconcile && !ownerDeveloper && <button className="button" type="button" disabled={mutation.isPending || detail.isFetching} onClick={() => operate("reconcile")}>只读核对</button>}
    </div>
    {mutation.isPending && <p role="status">正在提交审批操作…</p>}
    {mutation.isError && !mutation.variables?.controller.signal.aborted && <p className="workspace-alert workspace-alert-error" role="alert">{mutation.error instanceof ApiError ? mutation.error.message : "结果待确认，请刷新详情核对"}</p>}
    {current.execution_state === "ready" && <p className="approval-honesty">审批已批准，等待申请人恢复执行或服务端继续推进。</p>}
    {ownerDeveloper && <GovernedTaskPanel key={current.task_id} taskId={current.task_id} userId={userId} projectId={projectId} canOperate preview={current} onAccessDenied={onAccessDenied} />}
  </div>;
}
