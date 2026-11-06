"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useIdentity } from "@/hooks/use-identity";
import { useResourceBoundary, resourceError } from "@/hooks/use-resource-boundary";
import { getDashboard, type InsightWindow } from "@/services/dashboard";
import { taskLifecycles, taskListUrl } from "@/services/task-filters";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import type { ProjectAccess } from "@/types/api";

export function DashboardView() {
  const identity = useIdentity();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find((item) => item.project_id === (selectedProject ?? identity.data.projects[0]?.project_id));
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
  const [range, setRange] = useState(() => ({ days: 7, end: Math.floor(Date.now() / 1000) }));
  const window: InsightWindow = range.days ? { started_from: Math.max(0, range.end - range.days * 86400), started_before: range.end } : {};
  const snapshot = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "dashboard", range.days, range.end), enabled: !boundary.accessError, retry: false,
    queryFn: async ({ signal }) => {
      try { return await getDashboard(projectId, window, canReadTasks, canReadApprovals, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const current = !snapshot.isError && !boundary.accessError ? snapshot.data : undefined;
  function count(value: number | null | undefined, allowed: boolean) { return allowed ? value ?? "—" : "无读取权限"; }
  return <div className="page-stack">
    <div className="page-heading-row"><div><p className="eyebrow">DEV WORKSPACE</p><h1 className="page-title">研发总览</h1><p className="page-description">查看你的任务进展与可见审批</p></div><Link className="button button-primary" href={`/workspace?${new URLSearchParams({ project: projectId })}`}>打开工作台</Link></div>
    <div className="insights-controls"><label>项目<select className="workspace-select" aria-label="总览项目" value={projectId} onChange={(event) => useWorkspaceStore.getState().selectProject(event.target.value)}>{projects.map((item) => <option key={item.project_id} value={item.project_id}>{item.project_id}</option>)}</select></label><label>任务创建范围<select className="workspace-select" aria-label="总览时间范围" value={range.days} onChange={(event) => setRange({ days: Number(event.target.value), end: Math.floor(Date.now() / 1000) })}><option value={1}>近24小时</option><option value={7}>近7天</option><option value={30}>近30天</option><option value={0}>全部时间</option></select></label><button className="button" type="button" disabled={snapshot.isFetching || Boolean(boundary.accessError)} onClick={() => { const end = Math.floor(Date.now() / 1000); if (end === range.end) void snapshot.refetch(); else setRange({ ...range, end }); }}>刷新总览</button></div>
    {boundary.accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{boundary.accessError}<button className="text-link" type="button" disabled={boundary.busy} onClick={() => void boundary.retryAccess((signal) => getDashboard(projectId, window, canReadTasks, canReadApprovals, signal))}>重新检查权限</button></div> : <>
      {snapshot.isPending && <p className="resource-state" role="status">正在读取授权计数…</p>}
      {snapshot.isError && <p className="workspace-alert" role="alert">{resourceError(snapshot.error)}</p>}
      <div className="insight-metrics">
        <section className="panel insight-metric"><h2>任务总数</h2><strong data-testid="dashboard-total">{count(current?.tasks?.total, canReadTasks)}</strong><p>当前用户 · 所选创建范围</p></section>
        <section className="panel insight-metric"><h2>完成态任务</h2><strong data-testid="dashboard-completed">{count(current?.tasks?.completed, canReadTasks)}</strong><p>生命周期 completed</p></section>
        <section className="panel insight-metric"><h2>失败态任务</h2><strong>{count(current?.tasks?.failed, canReadTasks)}</strong><p>生命周期 failed</p></section>
        <section className="panel insight-metric"><h2>执行中任务</h2><strong>{count(current?.tasks?.running, canReadTasks)}</strong><p>生命周期 running</p></section>
        <section className="panel insight-metric"><h2>可见待审批</h2><strong data-testid="dashboard-pending">{count(current?.pendingApprovals, canReadApprovals)}</strong><p>当前项目 · 全时段 pending</p></section>
      </div>
      <p className="insight-scope">{range.days ? `${new Date((window.started_from ?? 0) * 1000).toLocaleString("zh-CN")} 至 ${new Date(range.end * 1000).toLocaleString("zh-CN")}，包含起点，排除终点。` : "任务创建时间不限。"}计数分别读取，状态可能随执行变化。业务结果以任务详情为准。{current && `读取完成于 ${new Date(current.fetchedAt).toLocaleString("zh-CN")}`}</p>
      <section className="panel insights-recent" aria-label="最近任务"><div className="task-list-heading"><h2 className="panel-title">最近任务</h2><Link className="text-link" href={taskListUrl(projectId, window)}>查看任务列表</Link></div>
        {!canReadTasks ? <p className="resource-state">当前角色没有私有任务读取权限</p> : current?.recent.length === 0 ? <p className="resource-state">所选创建范围内没有任务</p> : current?.recent.map((task) => <article className="insight-task" key={task.task_id}><div><Link className="text-link" href={taskListUrl(projectId, window, task.task_id)}>{task.summary || task.task_id}</Link><code>{task.task_id}</code><p>{new Date(task.started_at * 1000).toLocaleString("zh-CN")} · {task.workflow_id}</p></div><span className="status-tag">{taskLifecycles[task.lifecycle as keyof typeof taskLifecycles] ?? task.lifecycle}</span><Link className="text-link" href={`/observability?${new URLSearchParams({ project: projectId, task: task.task_id })}`}>查看轨迹</Link></article>)}
      </section>
      <section className="panel insight-links"><Link className="button" href="/approvals">进入审批中心</Link><Link className="button" href="/observability">执行观测</Link><p className="resource-hint">Token、费用和跨任务趋势的聚合数据待接入。</p></section>
    </>}
  </div>;
}
