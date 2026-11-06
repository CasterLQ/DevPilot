"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getAction, parseActionPreview } from "@/services/approvals";
import { cancelTask, getTask, reconcileTask, resumeGovernedTask } from "@/services/tasks";
import { taskCapabilities, safeIssueUrl, shouldPollApproval } from "@/services/governance-state";
import { getTaskPresentation } from "@/services/task-state";
import { ApiError, type ActionPreview, type TaskView } from "@/types/api";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { ProposalSnapshot } from "@/features/workspace/proposal-snapshot";

type TaskOperation = { kind: "resume" | "cancel" | "reconcile"; issueNumber?: number; controller: AbortController };

export function GovernedTaskPanel({ taskId, projectId, userId, canOperate, preview: suppliedPreview, onAccessDenied }: {
  taskId: string; projectId: string; userId: string; canOperate: boolean; preview?: ActionPreview; onAccessDenied?: (message: string) => void;
}) {
  const client = useQueryClient();
  const [accessError, setAccessError] = useState<string | null>(null);
  const [issueInput, setIssueInput] = useState("");
  const active = useRef(false);
  const pending = useRef<AbortController | null>(null);
  const taskKey = scopedQueryKey(userId, projectId, "task", taskId);
  const handleError = useCallback((error: unknown) => {
    if (active.current && error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      setAccessError(error.message); onAccessDenied?.(error.message);
      void client.cancelQueries({ queryKey: scopedQueryKey(userId, projectId) });
      client.removeQueries({ queryKey: scopedQueryKey(userId, projectId) });
    }
  }, [client, onAccessDenied, projectId, userId]);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; pending.current?.abort(); };
  }, []);
  const task = useQuery<TaskView>({
    queryKey: taskKey, enabled: !accessError, retry: false, refetchOnWindowFocus: false,
    refetchInterval: (query) => query.state.error || query.state.data?.is_terminal || query.state.data?.task_completed ? false : 5000,
    queryFn: async ({ signal }) => { try { return await getTask(taskId, projectId, signal); } catch (error) { handleError(error); throw error; } },
  });
  const actionId = task.data?.action_id;
  const action = useQuery<ActionPreview>({
    queryKey: scopedQueryKey(userId, projectId, "action", actionId ?? ""), enabled: Boolean(actionId && canOperate && !suppliedPreview && !accessError), retry: false, refetchOnWindowFocus: false,
    refetchInterval: (query) => !query.state.error && shouldPollApproval(query.state.data) ? 5000 : false,
    queryFn: async ({ signal }) => {
      try { return parseActionPreview(await getAction(actionId!, projectId, signal), { project_id: projectId, task_id: taskId, user_id: userId }); }
      catch (error) { handleError(error); throw error; }
    },
  });
  const current = !accessError && !task.isError && !action.isError ? task.data : undefined;
  const preview = suppliedPreview ?? action.data;
  const capability = current ? taskCapabilities(current, preview, userId, canOperate) : { resume: false, cancel: false, reconcile: false };
  const mutation = useMutation({
    retry: false,
    mutationFn: async ({ kind, issueNumber, controller }: TaskOperation) => {
      const unregister = useWorkspaceStore.getState().registerStream(controller);
      try {
        if (kind === "resume") return await resumeGovernedTask(taskId, projectId, controller.signal);
        if (kind === "cancel") return (await cancelTask(taskId, projectId, controller.signal)).task;
        const result = await reconcileTask(taskId, projectId, issueNumber, controller.signal);
        if (result.kind !== "task") throw new ApiError(409, "核对视图已变化，请刷新任务状态");
        return result.task;
      } finally { unregister(); }
    },
    onSuccess: async (updated, input) => {
      if (!active.current || input.controller.signal.aborted) return;
      client.setQueryData(taskKey, updated);
      await Promise.all([
        client.invalidateQueries({ queryKey: taskKey }),
        client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "tasks") }),
        client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "action") }),
        client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "approval") }),
        client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "approvals") }),
      ]);
    },
    onError: async (error, input) => {
      if (!active.current || input.controller.signal.aborted) return;
      handleError(error);
      if (!(error instanceof ApiError && [401, 403, 404].includes(error.status))) {
        await Promise.all([client.invalidateQueries({ queryKey: taskKey }), client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "action") })]);
      }
    },
    onSettled: (_data, _error, input) => { if (pending.current === input.controller) pending.current = null; },
  });
  function operate(kind: TaskOperation["kind"]) {
    if (pending.current || mutation.isPending || task.isFetching || action.isFetching || !capability[kind]) return;
    const controller = new AbortController(); pending.current = controller;
    mutation.mutate({ kind, controller, issueNumber: kind === "reconcile" && issueInput ? Number(issueInput) : undefined });
  }
  const inputValid = !issueInput || /^[1-9]\d*$/.test(issueInput) && Number.isSafeInteger(Number(issueInput));
  const issueUrl = safeIssueUrl(current?.issue_url);
  const showError = mutation.isError && !mutation.variables?.controller.signal.aborted;
  return <section className="governed-task-panel" aria-label="治理任务执行详情">
    <div className="governance-section-heading"><h3>治理任务执行</h3><button className="text-link" type="button" disabled={task.isFetching || Boolean(accessError)} onClick={() => { void task.refetch(); if (!suppliedPreview && actionId) void action.refetch(); }}>刷新执行状态</button></div>
    {accessError && <p className="workspace-alert workspace-alert-error" role="alert">{accessError}</p>}
    {!accessError && (task.isError || action.isError) && <p className="workspace-alert workspace-alert-error" role="alert">{task.error instanceof ApiError ? task.error.message : action.error instanceof ApiError ? action.error.message : "执行状态暂时不可用，请刷新"}</p>}
    {task.isPending && !accessError && <p role="status">正在读取执行状态…</p>}
    {current && <>
      <dl className="proposal-facts"><dt>业务结果</dt><dd data-testid="governance-business-status">{getTaskPresentation(current).label}</dd><dt>原生状态</dt><dd>{current.native_status ?? current.status}</dd><dt>操作状态</dt><dd>{current.operation_state ?? "尚无记录"}</dd><dt>原因</dt><dd>{current.reason_code ?? "—"}</dd></dl>
      {current.late_cancel && !suppliedPreview?.late_cancel && <p className="workspace-alert">取消请求与外部成功并存，请核对实际 Issue 结果。</p>}
      {issueUrl && <p><a className="text-link" href={issueUrl} target="_blank" rel="noreferrer">查看 Issue #{current.issue_number}</a></p>}
      {preview && !suppliedPreview && <details className="governance-preview"><summary>查看固定审批快照</summary><ProposalSnapshot preview={preview} /></details>}
      <div className="governance-operation-buttons">
        {capability.resume && <button type="button" className="button button-primary" disabled={mutation.isPending || task.isFetching || action.isFetching} onClick={() => operate("resume")}>恢复执行</button>}
        {capability.cancel && <button type="button" className="button button-reject" disabled={mutation.isPending || task.isFetching || action.isFetching} onClick={() => operate("cancel")}>取消任务</button>}
        {capability.reconcile && <><label className="governance-issue-input">已知 Issue 编号（可选）<input className="workspace-input" aria-label="核对 Issue 编号" inputMode="numeric" maxLength={16} value={issueInput} onChange={(event) => setIssueInput(event.target.value)} /></label><button type="button" className="button" disabled={mutation.isPending || !inputValid || task.isFetching || action.isFetching} onClick={() => operate("reconcile")}>只读核对</button></>}
      </div>
      {!inputValid && <p role="alert">Issue 编号须为正整数</p>}
      {mutation.isPending && <p role="status">正在读取本次操作结果…</p>}
      {showError && <p className="workspace-alert workspace-alert-error" role="alert">{mutation.error instanceof ApiError ? mutation.error.message : "操作结果待确认，请刷新执行状态后核对"}</p>}
    </>}
  </section>;
}
