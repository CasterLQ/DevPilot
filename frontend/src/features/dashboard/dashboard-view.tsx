"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useIdentity } from "@/hooks/use-identity";
import { useResourceBoundary, resourceError } from "@/hooks/use-resource-boundary";
import { getDashboard, type InsightWindow } from "@/services/dashboard";
import { taskLifecycles, taskListUrl } from "@/services/task-filters";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import type { ProjectAccess } from "@/types/api";
import { InsightFiltersBar } from "@/features/insights/insight-filters";
import { applyInsightFilters, formatInsightTime, insightSelection } from "@/services/insight-filters";
import { WorkspaceIntro } from "./workspace-intro";

export function DashboardView() {
  const identity = useIdentity();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const params = useSearchParams();
  const project = identity.data?.projects.find((item) => item.project_id === (params.get("project") ?? selectedProject ?? identity.data.projects[0]?.project_id));
  useEffect(() => { if (project && selectedProject !== project.project_id) useWorkspaceStore.getState().selectProject(project.project_id); }, [project, selectedProject]);
  if (identity.isPending) return <p className="resource-state">正在读取总览权限…</p>;
  if (identity.isError) return <p className="workspace-alert" role="alert">{resourceError(identity.error)}</p>;
  if (!project) return <p className="resource-state">当前没有可访问项目</p>;
  return <ScopedDashboard key={`${identity.data.user_id}:${project.project_id}:${project.roles.join(",")}`} userId={identity.data.user_id} project={project} projects={identity.data.projects} />;
}

function ScopedDashboard({ userId, project, projects }: { userId: string; project: ProjectAccess; projects: ProjectAccess[] }) {
  const projectId = project.project_id;
  const boundary = useResourceBoundary(userId, projectId, "dashboard");
  const canReadTasks = project.roles.some((role) => ["developer", "viewer"].includes(role));
  const canReadApprovals = project.roles.some((role) => ["developer", "approver"].includes(role));
  const params = useSearchParams();
  const [anchor] = useState(() => Math.floor(Date.now() / 1000));
  const selection = insightSelection(new URLSearchParams(params.toString()), anchor);
  const window: InsightWindow = selection.filters;
  function apply(filters: InsightWindow, range: string) {
    const next = applyInsightFilters(new URLSearchParams(params.toString()), filters, range);
    next.set("project", projectId);
    globalThis.window.history.pushState(null, "", `/dashboard?${next}`);
  }
  function traceUrl(taskId: string) {
    const query = applyInsightFilters(new URLSearchParams({ project: projectId }), window, selection.range);
    query.set("task", taskId);
    return `/observability?${query}`;
  }
  const snapshot = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "dashboard", window.started_from ?? "all", window.started_before ?? "all"), enabled: !boundary.accessError && !selection.error, retry: false,
    queryFn: async ({ signal }) => {
      try { return await getDashboard(projectId, window, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const current = !snapshot.isError && !snapshot.isFetching && !boundary.accessError && !selection.error ? snapshot.data : undefined;
  function count(value: number | null | undefined, allowed: boolean) { return !allowed || value === null ? "无读取权限" : value ?? "—"; }
  return <div className="page-stack">
    <div className="page-heading-row"><div><p className="eyebrow">DEV WORKSPACE</p><h1 className="page-title">研发总览</h1><p className="page-description">查看你的任务进展与可见审批</p></div><Link className="button button-primary" href={`/workspace?${new URLSearchParams({ project: projectId })}`}>打开工作台</Link></div>
    <WorkspaceIntro userId={userId} projectId={projectId} canRun={project.roles.includes("developer")} canReadTasks={canReadTasks} canApprove={canReadApprovals} />
    <div className="insights-controls"><label>项目<select className="workspace-select" aria-label="总览项目" value={projectId} onChange={(event) => { const next = new URLSearchParams(params.toString()); next.set("project", event.target.value); useWorkspaceStore.getState().selectProject(event.target.value); globalThis.window.history.pushState(null, "", `/dashboard?${next}`); }}>{projects.map((item) => <option key={item.project_id} value={item.project_id}>{item.project_id}</option>)}</select></label><button className="button" type="button" disabled={snapshot.isFetching || Boolean(boundary.accessError) || Boolean(selection.error)} onClick={() => void snapshot.refetch()}>刷新总览</button></div>
    <InsightFiltersBar key={`${selection.range}:${window.started_from}:${window.started_before}`} filters={window} range={selection.range} prefix="总览" onApply={apply} />
    {selection.error && <p className="workspace-alert" role="alert">{selection.error}<button className="text-link" type="button" onClick={() => apply({}, "0")}>清除时间筛选</button></p>}
    {boundary.accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{boundary.accessError}<button className="text-link" type="button" disabled={boundary.busy} onClick={() => void boundary.retryAccess((signal) => getDashboard(projectId, window, signal))}>重新检查权限</button></div> : <>
      {snapshot.isFetching && <p className="resource-state" role="status">正在读取授权快照…</p>}
      {snapshot.isError && <p className="workspace-alert" role="alert">{resourceError(snapshot.error)}</p>}
      <div className="insight-metrics">
        <section className="panel insight-metric"><h2>任务总数</h2><strong data-testid="dashboard-total">{count(current?.task_counts === null ? null : current?.task_counts?.total, canReadTasks)}</strong><p>当前用户 · 所选创建范围</p></section>
        <section className="panel insight-metric"><h2>完成态任务</h2><strong data-testid="dashboard-completed">{count(current?.task_counts === null ? null : current ? current.task_counts?.by_lifecycle.completed ?? 0 : undefined, canReadTasks)}</strong><p>生命周期 completed · 业务结果见详情</p></section>
        <section className="panel insight-metric"><h2>失败态任务</h2><strong>{count(current?.task_counts === null ? null : current ? current.task_counts?.by_lifecycle.failed ?? 0 : undefined, canReadTasks)}</strong><p>生命周期 failed</p></section>
        <section className="panel insight-metric"><h2>执行中任务</h2><strong>{count(current?.task_counts === null ? null : current ? current.task_counts?.by_lifecycle.running ?? 0 : undefined, canReadTasks)}</strong><p>生命周期 running</p></section>
        <section className="panel insight-metric"><h2>可见待审批</h2><strong data-testid="dashboard-pending">{count(current?.pending_approvals === null ? null : current?.pending_approvals?.count, canReadApprovals)}</strong><p>{current?.pending_approvals?.scope === "project" ? "项目可见范围" : "本人可见范围"} · 全时段 pending</p></section>
      </div>
      <p className="insight-scope">任务创建范围：{window.started_from === undefined ? "不限起点" : formatInsightTime(window.started_from)} 至 {window.started_before === undefined ? "不限终点" : formatInsightTime(window.started_before)}，包含起点，排除终点。{current && `服务端授权快照：${formatInsightTime(current.generated_at)}。`}任务与审批计数来自同一快照，审批独立采用全时段范围。完成态不等同业务成功。</p>
      {current?.task_counts && <section className="panel lifecycle-summary" aria-label="任务生命周期分布"><h2 className="panel-title">生命周期分布</h2><div>{Object.entries(current.task_counts.by_lifecycle).map(([state, total]) => <span className="status-tag" key={state}>{taskLifecycles[state as keyof typeof taskLifecycles] ?? state} {total}</span>)}</div></section>}
      <section className="panel insights-recent" aria-label="最近任务"><div className="task-list-heading"><h2 className="panel-title">最近任务</h2><Link className="text-link" href={taskListUrl(projectId, window)}>查看任务列表</Link></div>
        {!canReadTasks || current?.recent_tasks === null ? <p className="resource-state">当前角色没有私有任务读取权限</p> : current?.recent_tasks?.length === 0 ? <p className="resource-state">所选创建范围内没有任务</p> : current?.recent_tasks?.map((task) => <article className="insight-task" key={task.task_id}><div><Link className="text-link" href={taskListUrl(projectId, window, task.task_id)}>{task.summary || task.task_id}</Link><code>{task.task_id}</code><p>{formatInsightTime(task.started_at)} · {task.workflow_id}</p></div><span className="status-tag">{taskLifecycles[task.lifecycle as keyof typeof taskLifecycles] ?? task.lifecycle}</span><Link className="text-link" href={traceUrl(task.task_id)}>查看轨迹</Link></article>)}
      </section>
      <section className="panel insight-links"><Link className="button" href="/approvals">进入审批中心</Link><Link className="button" href={`/observability?${applyInsightFilters(new URLSearchParams({ project: projectId }), window, selection.range)}`}>跨任务执行观测</Link><p className="resource-hint">在执行观测中查看上报覆盖、工具来源、独立耗时和UTC趋势。</p></section>
    </>}
  </div>;
}
