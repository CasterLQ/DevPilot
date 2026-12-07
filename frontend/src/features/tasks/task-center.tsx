"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useIdentity } from "@/hooks/use-identity";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { listTasks } from "@/services/tasks";
import { controlLifecycles, controlLifecycleLabels, type ControlTask } from "@/types/control-task";
import { projectPermissions } from "@/types/identity";
import { TaskDetail } from "./task-detail";
import { useResourceBoundary } from "@/hooks/use-resource-boundary";
import { ApiError } from "@/types/api";

export function TaskCenter() {
  const identity = useIdentity();
  const params = useSearchParams();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const selectProject = useWorkspaceStore((state) => state.selectProject);
  const projectId = params.get("project") ?? selectedProject ?? "";
  const project = identity.data?.projects.find((item) => item.project_id === projectId);
  useEffect(() => { if (project && projectId !== selectedProject) selectProject(projectId); }, [project, projectId, selectedProject, selectProject]);
  if (identity.isPending) return <p className="resource-state">正在读取任务权限…</p>;
  if (identity.isError) return <p role="alert">{identity.error.message}</p>;
  const permissions = projectPermissions(identity.data, projectId);
  if (!project || !permissions.read) return <p role="alert">当前项目没有任务读取权限</p>;
  return <ScopedTaskCenter key={`${identity.data.tenant_id}:${identity.data.user_id}:${projectId}:${project.role}`} projectId={projectId} userId={identity.data.user_id} canOperate={permissions.analyze} />;
}

function ScopedTaskCenter({ projectId, userId, canOperate }: { projectId: string; userId: string; canOperate: boolean }) {
  const params = useSearchParams();
  const lifecycle = params.get("lifecycle") ?? "";
  const offset = Number(params.get("offset") ?? 0);
  const taskId = params.get("task") ?? "";
  const [lookup, setLookup] = useState("");
  const boundary = useResourceBoundary(userId, projectId, "tasks");
  const denied = boundary.accessError;
  const invalid = !Number.isSafeInteger(offset) || offset < 0 || (lifecycle !== "" && !controlLifecycles.includes(lifecycle as ControlTask["lifecycle"]));
  const list = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "tasks", lifecycle, offset), retry: false, enabled: !invalid && !denied,
    queryFn: async ({ signal }) => {
      try { return await listTasks(projectId, { lifecycle: lifecycle as ControlTask["lifecycle"] || undefined, offset, limit: 20 }, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  function navigate(state = lifecycle, pageOffset = offset, task = taskId) {
    const query = new URLSearchParams({ project: projectId, offset: String(pageOffset) });
    if (state) query.set("lifecycle", state);
    if (task) query.set("task", task);
    window.history.pushState(null, "", `/tasks?${query}`);
  }
  return <div className="page-stack">
    <div className="page-heading-row"><div><h1 className="page-title">任务中心</h1><p className="page-description">本人任务、执行结果与历史会话</p></div>{canOperate && <Link className="button button-primary" href={`/workspace?project=${encodeURIComponent(projectId)}`}>新建任务</Link>}</div>
    <section className="panel task-browser-controls"><label className="task-project-label">任务状态<select className="workspace-select" aria-label="任务状态" value={lifecycle} onChange={(event) => navigate(event.target.value, 0, "")}><option value="">全部状态</option>{controlLifecycles.map((state) => <option key={state} value={state}>{controlLifecycleLabels[state]}</option>)}</select></label><button className="button" onClick={() => void list.refetch()}>刷新任务列表</button></section>
    <form className="panel task-direct-lookup" onSubmit={(event) => { event.preventDefault(); if (/^[a-zA-Z0-9_-]{1,128}$/.test(lookup.trim())) navigate(lifecycle, offset, lookup.trim()); }}><label htmlFor="task-id-lookup">任务 ID</label><input id="task-id-lookup" className="workspace-input" value={lookup} onChange={(event) => setLookup(event.target.value)} maxLength={128} required pattern="[a-zA-Z0-9_-]+" /><button className="button">查询</button></form>
    {invalid && <p className="workspace-alert" role="alert">筛选参数无效，请重新选择状态。</p>}
    {denied ? <p className="workspace-alert" role="alert">{denied}<button className="text-link" onClick={() => void boundary.retryAccess((signal) => listTasks(projectId, {}, signal))}>重新读取</button></p> : <div className="task-browser-layout">
      <section className="panel task-list-panel" aria-label="任务列表"><div className="task-list-heading"><h2 className="panel-title">任务记录 {list.data?.total ?? "—"}</h2></div>
        {list.isPending && <p className="resource-state">正在读取任务…</p>}{list.isError && <p className="workspace-alert" role="alert">{list.error.message}</p>}
        {!list.isError && list.data?.items.map((task) => <button key={task.task_id} className={`task-list-row ${task.task_id === taskId ? "task-list-selected" : ""}`} onClick={() => navigate(lifecycle, offset, task.task_id)} aria-pressed={task.task_id === taskId}><span className="task-row-title">{task.summary}</span><span className="task-row-status">{controlLifecycleLabels[task.lifecycle as ControlTask["lifecycle"]]}</span><code>{task.task_id}</code><span className="task-row-meta">{new Date(task.started_at * 1000).toLocaleString("zh-CN")}</span></button>)}
        {list.data?.total === 0 && <p className="resource-state">当前没有符合条件的任务。</p>}
        {list.data && <div className="governance-pagination task-list-pagination"><button className="text-link" disabled={!offset || list.isFetching} onClick={() => navigate(lifecycle, Math.max(0, offset - 20), "")}>上一页</button><span>共 {list.data.total} 条</span><button className="text-link" disabled={offset + 20 >= list.data.total || list.isFetching} onClick={() => navigate(lifecycle, offset + 20, "")}>下一页</button></div>}
      </section><div className="panel task-detail-panel">{taskId && !invalid ? <TaskDetail key={taskId} taskId={taskId} userId={userId} projectId={projectId} canOperate={false} onAccessDenied={(message) => boundary.onError(new ApiError(403, message))} /> : <p className="resource-state">选择任务查看报告，或在工作台查看会话与执行轨迹。</p>}</div>
    </div>}
  </div>;
}
