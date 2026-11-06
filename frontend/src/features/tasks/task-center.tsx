"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { ArrowRight, Clock3, Search } from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { listTasks } from "@/services/tasks";
import { parseTaskLocation, taskListUrl, taskLifecycles } from "@/services/task-filters";
import { ApiError, type ProjectAccess, type TaskFilters } from "@/types/api";
import { TaskFilterForm } from "./task-filter-form";
import { TaskDetail } from "./task-detail";

export function TaskCenter() {
  const identity = useIdentity();
  const params = useSearchParams();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const selectProject = useWorkspaceStore((state) => state.selectProject);
  const urlProject = params.get("project");
  const projectId = urlProject ?? selectedProject ?? identity.data?.projects[0]?.project_id;
  const project = identity.data?.projects.find((item) => item.project_id === projectId);
  useEffect(() => {
    if (project && projectId && selectedProject !== projectId) selectProject(projectId);
  }, [project, projectId, selectProject, selectedProject]);

  if (identity.isPending) return <p className="resource-state">正在检查任务访问权限…</p>;
  if (identity.isError) return <p className="workspace-alert" role="alert">{identity.error.message}</p>;
  if (!project || !projectId) return <div className="workspace-alert" role="alert">当前账号没有该项目的任务访问权限。<Link className="text-link" href="/tasks">返回授权项目</Link></div>;
  if (!project.roles.some((role) => ["viewer", "developer"].includes(role))) return <p className="workspace-alert" role="alert">当前项目没有任务读取权限</p>;
  return <ScopedTaskCenter key={`${identity.data.user_id}:${projectId}:${project.roles.join(",")}`} userId={identity.data.user_id} projectId={projectId} projects={identity.data.projects} canOperate={project.roles.includes("developer")} />;
}

function ScopedTaskCenter({ userId, projectId, projects, canOperate }: { userId: string; projectId: string; projects: ProjectAccess[]; canOperate: boolean }) {
  const params = useSearchParams();
  const location = parseTaskLocation(new URLSearchParams(params.toString()));
  const { filters, taskId } = location;
  const client = useQueryClient();
  const active = useRef(false);
  const [accessError, setAccessError] = useState<string | null>(null);
  const [taskInput, setTaskInput] = useState("");
  const [lookupError, setLookupError] = useState<string | null>(null);
  const onAccessDenied = useCallback((message: string) => {
    if (active.current) setAccessError(message);
  }, [setAccessError]);

  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      for (const resource of ["tasks", "task", "action"]) {
        const key = scopedQueryKey(userId, projectId, resource);
        void client.cancelQueries({ queryKey: key });
        client.removeQueries({ queryKey: key });
      }
    };
  }, [client, projectId, userId]);
  useEffect(() => {
    if (!accessError) return;
    const key = scopedQueryKey(userId, projectId);
    void client.cancelQueries({ queryKey: key });
    client.removeQueries({ queryKey: key });
  }, [accessError, client, projectId, userId]);

  const list = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "tasks", JSON.stringify(filters)),
    enabled: !accessError && !location.error, retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try {
        try { return await listTasks(projectId, filters, signal); }
        catch (error) {
          if (!(error instanceof ApiError) || error.status !== 409) throw error;
          signal.throwIfAborted();
          return await listTasks(projectId, filters, signal);
        }
      } catch (error) {
        if (!signal.aborted && error instanceof ApiError && [401, 403, 404].includes(error.status)) onAccessDenied(error.message);
        throw error;
      }
    },
  });
  const page = !accessError && !list.isError && !location.error ? list.data : undefined;
  function navigate(next: TaskFilters, selected = "", project = projectId) {
    window.history.pushState(null, "", taskListUrl(project, next, selected));
  }
  function lookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const id = taskInput.trim();
    if (!/^[a-zA-Z0-9_-]{1,128}$/.test(id)) { setLookupError("任务 ID 格式无效"); return; }
    setLookupError(null);
    navigate(filters, id);
  }
  return <div className="page-stack">
    <div className="page-heading-row">
      <div><p className="eyebrow">RUN HISTORY</p><h1 className="page-title">任务中心</h1><p className="page-description">查看项目内的任务记录、执行轨迹和治理结果</p></div>
      <Link href={`/workspace?${new URLSearchParams({ project: projectId })}`} className="button button-primary">新建任务<ArrowRight size={14} /></Link>
    </div>
    <section className="panel task-browser-controls">
      <label className="task-project-label">授权项目<select className="workspace-select" aria-label="授权项目" value={projectId} onChange={(event) => navigate({ ...filters, offset: 0 }, "", event.target.value)}>
        {projects.map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}
      </select></label>
      <TaskFilterForm key={JSON.stringify(location.draft)} initial={location.draft} onApply={(next) => navigate(next)} />
    </section>
    <form className="panel task-direct-lookup" onSubmit={lookup}>
      <label htmlFor="task-id-lookup">任务 ID</label><input id="task-id-lookup" className="workspace-input" maxLength={128} placeholder="直接打开任务详情" value={taskInput} onChange={(event) => setTaskInput(event.target.value)} />
      <button className="button" type="submit" disabled={!taskInput.trim() || Boolean(accessError)}><Search size={14} />查询</button>
      {lookupError && <p role="alert">{lookupError}</p>}
    </form>
    {location.error && <p className="workspace-alert workspace-alert-error" role="alert">{location.error}，请修改筛选或清除筛选。</p>}
    {accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{accessError}<button className="text-link" type="button" onClick={() => setAccessError(null)}>重新检查权限</button></div> : <div className="task-browser-layout">
      <section className="panel task-list-panel" aria-label="任务列表">
        <div className="task-list-heading"><h2 className="panel-title">任务记录 <span>{page?.total ?? "—"}</span></h2><button className="text-link" type="button" disabled={list.isFetching || Boolean(location.error)} onClick={() => void list.refetch()}>刷新任务列表</button></div>
        {list.isFetching && <p className="resource-state" role="status">正在读取任务列表…</p>}
        {list.isError && <p className="workspace-alert workspace-alert-error" role="alert">{list.error instanceof ApiError && list.error.status === 409 ? "任务状态正在变化，请手动刷新列表" : list.error instanceof ApiError && list.error.status === 422 ? "筛选条件未被接受，请修改后重新提交" : list.error.message}</p>}
        {page?.items.length === 0 && <p className="resource-state">本页没有任务，共 {page.total} 条</p>}
        {page?.items.map((task) => <button className={`task-list-row ${taskId === task.task_id ? "task-list-selected" : ""}`} type="button" key={task.task_id} aria-pressed={taskId === task.task_id} onClick={() => navigate(filters, task.task_id)}>
          <span className="task-row-title">{task.summary || "未提供任务摘要"}</span>
          <span className="task-row-status">{taskLifecycles[task.lifecycle as keyof typeof taskLifecycles] ?? `未知状态（${task.lifecycle}）`}</span>
          <code>{task.task_id}</code><span className="task-row-meta"><Clock3 size={12} />{new Date(task.started_at * 1000).toLocaleString("zh-CN")}</span>
          <span className="task-row-meta">{task.workflow_id} · {task.status}</span>
        </button>)}
        {page && <div className="governance-pagination task-list-pagination">
          <button className="text-link" type="button" disabled={!filters.offset || list.isFetching} onClick={() => navigate({ ...filters, offset: Math.max(0, (filters.offset ?? 0) - page.limit) })}>上一页</button>
          <span>第 {Math.floor((filters.offset ?? 0) / page.limit) + 1} 页 · 共 {page.total} 条</span>
          <button className="text-link" type="button" disabled={(filters.offset ?? 0) + page.limit >= page.total || list.isFetching} onClick={() => navigate({ ...filters, offset: (filters.offset ?? 0) + page.limit })}>下一页</button>
          {(filters.offset ?? 0) >= page.total && Boolean(filters.offset) && <button className="text-link" type="button" onClick={() => navigate({ ...filters, offset: Math.max(0, Math.ceil(page.total / page.limit) - 1) * page.limit })}>返回有效页</button>}
        </div>}
      </section>
      <div className="panel task-detail-panel">{taskId && !location.error ? <TaskDetail key={taskId} taskId={taskId} userId={userId} projectId={projectId} canOperate={canOperate} onAccessDenied={onAccessDenied} /> : <p className="resource-state">选择任务查看详情，或通过任务 ID 打开。</p>}</div>
    </div>}
  </div>;
}
