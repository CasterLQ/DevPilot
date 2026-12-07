"use client";

import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Clock3 } from "lucide-react";
import { getTask } from "@/services/tasks";
import { getTaskPresentation } from "@/services/task-state";
import { safeIssueUrl } from "@/services/governance-state";
import { scopedQueryKey } from "@/stores/workspace-store";
import { ApiError, type TaskView } from "@/types/api";
import { GovernedTaskPanel } from "./governed-task-panel";

export function TaskDetail({ taskId, userId, projectId, canOperate, onAccessDenied }: {
  taskId: string; userId: string; projectId: string; canOperate: boolean; onAccessDenied: (message: string) => void;
}) {
  const active = useRef(false);
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const task = useQuery<TaskView>({
    queryKey: scopedQueryKey(userId, projectId, "task", taskId), retry: false, refetchOnWindowFocus: false,
    refetchInterval: (query) => query.state.error || query.state.data?.is_terminal || query.state.data?.task_completed ? false : 5000,
    queryFn: async ({ signal }) => {
      try { return await getTask(taskId, projectId, signal); }
      catch (error) {
        if (active.current && !signal.aborted && error instanceof ApiError && [401, 403, 404].includes(error.status)) onAccessDenied(error.message);
        throw error;
      }
    },
  });
  if (task.isPending) return <p className="resource-state" role="status">正在读取任务详情…</p>;
  if (task.isError) return <div className="workspace-alert workspace-alert-error" role="alert">{task.error.message}<button type="button" className="text-link" onClick={() => void task.refetch()}>刷新任务详情</button></div>;
  const current = task.data;
  const presentation = getTaskPresentation(current);
  const workspaceUrl = `/workspace?${new URLSearchParams({ project: projectId, task: current.task_id, session: current.session_id })}`;
  const issueUrl = safeIssueUrl(current.issue_url);
  const governed = current.workflow_id === "devpilot-publish-issue";
  return <section className="task-detail" aria-label="任务详情">
    <div className="task-detail-heading"><h2 className="panel-title">任务详情</h2><button className="text-link" type="button" disabled={task.isFetching} onClick={() => void task.refetch()}>刷新任务详情</button></div>
    <section className="task-summary">
      <div><p className="panel-overline">TASK {current.task_id}</p><h3 className="panel-title">{typeof current.content?.goal === "string" ? current.content.goal : "DevPilot 研发任务"}</h3></div>
      <span className={`status-tag ${presentation.isBusinessSuccess ? "" : "status-pending"}`}>{presentation.label}</span>
      <dl className="task-summary-facts">
        <dt>项目</dt><dd>{current.project_id}</dd><dt>工作流</dt><dd>{current.workflow_id ?? "—"}</dd>
        <dt>业务结果</dt><dd>{current.outcome ?? "—"}</dd><dt>业务完成</dt><dd>{presentation.isBusinessSuccess ? "是" : "否"}</dd>
        <dt>原生状态</dt><dd>{current.native_status ?? current.status}</dd><dt>操作状态</dt><dd>{current.operation_state ?? "—"}</dd>
        <dt>会话</dt><dd><code>{current.session_id}</code></dd>
      </dl>
      <Link className="button" href={workspaceUrl}>在工作台查看会话</Link>
    </section>
    {governed && canOperate ? <GovernedTaskPanel taskId={taskId} userId={userId} projectId={projectId} canOperate onAccessDenied={onAccessDenied} /> : <>
      {current.reason_code && <p className="workspace-alert">{current.reason_code}</p>}
      {current.late_cancel && <p className="workspace-alert">取消请求与外部成功并存，请核对实际 Issue 结果。</p>}
      {issueUrl && <a className="text-link" href={issueUrl} target="_blank" rel="noreferrer">查看 Issue #{current.issue_number}</a>}
    </>}
    <section className="task-events-panel"><h3 className="panel-title">持久化执行轨迹 · {current.events.length}</h3>
      {current.events.length === 0 ? <Link className="text-link" href={workspaceUrl}>在工作台读取执行轨迹</Link> : <ol className="event-list">{current.events.map((event) => <li className="event-item" key={event.event_id}>
        <span className="event-icon"><Clock3 size={12} /></span><span className="event-body"><span className="event-name">{event.stage || event.event_type}</span><span className="event-meta">{new Date(event.timestamp).toLocaleString("zh-CN")} · {event.status || event.event_type}</span>
          {event.summary && <span className="event-summary">{Object.entries(event.summary).map(([key, value]) => `${key} ${typeof value === "object" ? JSON.stringify(value) : String(value)}`).join(" · ")}</span>}
        </span>
      </li>)}</ol>}
    </section>
    {current.content && <section className="task-result-panel"><h3 className="panel-title">任务结果</h3><pre className="report-text">{JSON.stringify(current.content, null, 2)}</pre></section>}
  </section>;
}
