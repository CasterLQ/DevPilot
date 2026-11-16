"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useIdentity } from "@/hooks/use-identity";
import { useResourceBoundary, resourceError } from "@/hooks/use-resource-boundary";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { getTask, listTasks } from "@/services/tasks";
import { parseTaskLocation } from "@/services/task-filters";
import { summarizeTrace } from "@/services/trace-summary";
import { TaskInspector } from "@/features/workspace/task-inspector";
import { AggregateMetrics } from "./aggregate-metrics";
import { InsightFiltersBar } from "@/features/insights/insight-filters";
import { applyInsightFilters, formatInsightTime, insightSelection } from "@/services/insight-filters";
import { getObservabilitySummary } from "@/services/insights";
import type { ProjectAccess, TaskView } from "@/types/api";

export function ObservabilityView() {
  const identity = useIdentity();
  const params = useSearchParams();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const projectId = params.get("project") ?? selectedProject ?? identity.data?.projects[0]?.project_id;
  const project = identity.data?.projects.find((item) => item.project_id === projectId);
  const selectProject = useWorkspaceStore((state) => state.selectProject);
  useEffect(() => { if (project && selectedProject !== projectId) selectProject(project.project_id); }, [project, projectId, selectProject, selectedProject]);
  if (identity.isPending) return <p className="resource-state">正在检查观测权限…</p>;
  if (identity.isError) return <p className="workspace-alert" role="alert">{resourceError(identity.error)}</p>;
  if (!project) return <p className="workspace-alert" role="alert">当前账号没有该项目的观测权限。<Link href="/observability">返回授权项目</Link></p>;
  if (!project.roles.some((role) => ["viewer", "developer"].includes(role))) return <p className="workspace-alert" role="alert">当前角色没有私有任务轨迹读取权限。<Link href="/approvals">查看审批预览</Link></p>;
  return <ScopedObservability key={`${identity.data.user_id}:${project.project_id}:${project.roles.join(",")}`} userId={identity.data.user_id} projectId={project.project_id} projects={identity.data.projects} />;
}

function ScopedObservability({ userId, projectId, projects }: { userId: string; projectId: string; projects: ProjectAccess[] }) {
  const params = useSearchParams();
  const location = parseTaskLocation(new URLSearchParams(params.toString()));
  const taskId = location.taskId;
  const q = location.filters.q ?? "";
  const offset = location.filters.offset ?? 0;
  const boundary = useResourceBoundary(userId, projectId, "observability");
  const [anchor] = useState(() => Math.floor(Date.now() / 1000));
  const selection = insightSelection(new URLSearchParams(params.toString()), anchor, true);
  const filters = selection.filters;
  const summary = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "observability", "summary", filters.started_from ?? "all", filters.started_before ?? "all", JSON.stringify(filters.workflow_id ?? null)),
    enabled: !boundary.accessError && !selection.error, retry: false,
    queryFn: async ({ signal }) => {
      try { return await getObservabilitySummary(projectId, filters, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const [lookup, setLookup] = useState("");
  const [lookupError, setLookupError] = useState<string | null>(null);
  const list = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "observability", "tasks", q, offset, filters.started_from ?? "all", filters.started_before ?? "all", JSON.stringify(filters.workflow_id ?? null)), enabled: !boundary.accessError && !location.error && !selection.error, retry: false,
    queryFn: async ({ signal }) => {
      try { return await listTasks(projectId, { ...filters, q, offset, limit: 20 }, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  function navigate(selected = "", nextOffset = offset, nextQ = q, nextProject = projectId) {
    const query = new URLSearchParams(params.toString());
    query.set("project", nextProject); query.set("offset", String(nextOffset));
    if (nextQ) query.set("q", nextQ); else query.delete("q");
    if (selected) query.set("task", selected); else query.delete("task");
    if (nextProject !== projectId) useWorkspaceStore.getState().selectProject(nextProject);
    window.history.pushState(null, "", `/observability?${query}`);
  }
  function openTask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const id = lookup.trim();
    if (!/^[a-zA-Z0-9_-]{1,128}$/.test(id)) { setLookupError("任务 ID 格式无效"); return; }
    setLookupError(null); navigate(id);
  }
  const page = !list.isError && !boundary.accessError && !location.error && !selection.error ? list.data : undefined;
  const aggregate = !summary.isError && !summary.isFetching && !boundary.accessError && !selection.error ? summary.data : undefined;
  return <div className="page-stack">
    <div className="page-heading-row"><div><p className="eyebrow">EXECUTION OBSERVABILITY</p><h1 className="page-title">执行观测</h1><p className="page-description">跨任务指标、UTC趋势与单任务持久执行轨迹</p></div><Link className="button" href="/dashboard">返回总览</Link></div>
    <label className="resource-project">项目<select className="workspace-select" aria-label="观测项目" value={projectId} onChange={(event) => navigate("", 0, q, event.target.value)}>{projects.map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}</select></label>
    <InsightFiltersBar key={`${selection.range}:${filters.started_from}:${filters.started_before}:${filters.workflow_id}`} filters={filters} range={selection.range} prefix="观测" workflow onApply={(next, range) => { const query = applyInsightFilters(new URLSearchParams(params.toString()), next, range); query.set("project", projectId); window.history.pushState(null, "", `/observability?${query}`); }} />
    {selection.error && <p className="workspace-alert" role="alert">{selection.error}<button className="text-link" type="button" onClick={() => window.history.pushState(null, "", `/observability?project=${encodeURIComponent(projectId)}&range=0`)}>清除观测筛选</button></p>}
    {boundary.accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{boundary.accessError}<button className="text-link" type="button" disabled={boundary.busy} onClick={() => void boundary.retryAccess((signal) => getObservabilitySummary(projectId, filters, signal))}>重新检查权限</button></div> : <>
      <section className="aggregate-stack" aria-label="跨任务观测汇总"><div className="resource-action-row"><h2 className="panel-title">跨任务授权快照</h2><button className="button" type="button" disabled={summary.isFetching || Boolean(selection.error)} onClick={() => void summary.refetch()}>刷新观测汇总</button></div>
        {summary.isFetching && <p className="resource-state" role="status">正在读取聚合快照…</p>}
        {summary.isError && <p className="workspace-alert" role="alert">{resourceError(summary.error)}</p>}
        {aggregate && <><p className="insight-scope">服务端快照：{formatInsightTime(aggregate.generated_at)}。创建范围：{aggregate.window.started_from === null ? "不限起点" : formatInsightTime(aggregate.window.started_from)} 至 {aggregate.window.started_before === null ? "不限终点" : formatInsightTime(aggregate.window.started_before)}，包含起点、排除终点。工作流：{aggregate.workflow_id ?? "全部"}。任务搜索仅影响下方列表。</p><AggregateMetrics summary={aggregate} /></>}
      </section>
      <form className="panel task-direct-lookup" onSubmit={openTask}><label htmlFor="trace-task-id">任务 ID</label><input id="trace-task-id" className="workspace-input" value={lookup} maxLength={128} onChange={(event) => setLookup(event.target.value)} placeholder="直接读取任务轨迹" /><button className="button" type="submit" disabled={!lookup.trim()}>打开轨迹</button>{lookupError && <p role="alert">{lookupError}</p>}</form>
      {location.error && <p className="workspace-alert" role="alert">{location.error}<button className="text-link" type="button" onClick={() => navigate("", 0, "")}>清除查询条件</button></p>}
      <div className="observation-layout"><section className="panel" aria-label="观测任务列表"><form className="resource-filters" onSubmit={(event) => { event.preventDefault(); navigate("", 0, String(new FormData(event.currentTarget).get("search") ?? "")); }}><input key={q} name="search" className="workspace-input" aria-label="搜索观测任务" defaultValue={q} maxLength={200} placeholder="搜索任务或摘要" /><button className="button" type="submit">搜索</button></form>
        <div className="task-list-heading"><h2 className="panel-title">授权任务 {page?.total ?? "—"}</h2><button className="text-link" type="button" disabled={list.isFetching || Boolean(location.error)} onClick={() => void list.refetch()}>刷新任务列表</button></div>
        {list.isPending && !location.error && <p className="resource-state">正在读取任务…</p>}{list.isError && <p className="workspace-alert" role="alert">{resourceError(list.error)}</p>}
        {page?.items.length === 0 && <p className="resource-state">本页没有任务，共 {page.total} 条</p>}
        {page?.items.map((task) => <button key={task.task_id} type="button" className={`task-list-row ${task.task_id === taskId ? "task-list-selected" : ""}`} aria-pressed={task.task_id === taskId} onClick={() => navigate(task.task_id)}><span className="task-row-title">{task.summary}</span><code>{task.task_id}</code><span className="task-row-meta">{task.lifecycle} · {new Date(task.started_at * 1000).toLocaleString("zh-CN")}</span></button>)}
        {page && <div className="governance-pagination resource-pagination"><button className="text-link" type="button" disabled={!offset || list.isFetching} onClick={() => navigate("", Math.max(0, offset - 20))}>上一页</button><span>第 {Math.floor(offset / 20) + 1} 页 · 共 {page.total} 条</span><button className="text-link" type="button" disabled={offset + 20 >= page.total || list.isFetching} onClick={() => navigate("", offset + 20)}>下一页</button></div>}
      </section><div>{taskId && !location.error && !selection.error ? <TraceDetail key={taskId} taskId={taskId} userId={userId} projectId={projectId} onError={boundary.onError} /> : <p className="panel resource-state">选择任务查看执行轨迹</p>}</div></div>
    </>}
  </div>;
}

function TraceDetail({ taskId, userId, projectId, onError }: { taskId: string; userId: string; projectId: string; onError: (error: unknown) => void }) {
  const task = useQuery<TaskView>({
    queryKey: scopedQueryKey(userId, projectId, "observability", "task", taskId), retry: false,
    refetchInterval: (query) => query.state.error || query.state.data?.is_terminal || query.state.data?.task_completed ? false : 5000,
    queryFn: async ({ signal }) => {
      try { return await getTask(taskId, projectId, signal); }
      catch (error) { if (!signal.aborted) onError(error); throw error; }
    },
  });
  if (task.isPending) return <p className="panel resource-state">正在读取轨迹…</p>;
  if (task.isError) return <div className="workspace-alert" role="alert">{resourceError(task.error)}<button className="text-link" type="button" onClick={() => void task.refetch()}>刷新轨迹</button></div>;
  const summary = summarizeTrace(task.data.events);
  return <section className="trace-detail" aria-label="任务执行观测">
    <div className="panel trace-overview"><div className="resource-action-row"><h2 className="panel-title">当前任务观测</h2><button className="text-link" type="button" disabled={task.isFetching} onClick={() => void task.refetch()}>刷新轨迹</button></div>
      <div className="trace-numbers"><div><span>返回事件</span><strong>{summary.events.length}</strong></div><div><span>工具完成事件</span><strong data-testid="trace-tools-succeeded">{summary.toolsSucceeded}</strong></div><div><span>工具失败事件</span><strong data-testid="trace-tools-failed">{summary.toolsFailed}</strong></div><div><span>角色上报 Token</span><strong data-testid="trace-tokens">{summary.reportedTokens ?? "未采集"}</strong></div></div>
      <p className="resource-hint">Token字段覆盖 {summary.modelTerminals ? `${summary.usageSamples}/${summary.modelTerminals} 条角色终态` : "未采集角色终态"}。角色执行可包含工具及多次模型调用，时长分别展示。</p>
      <Link className="text-link" href={`/workspace?${new URLSearchParams({ project: projectId, task: taskId, session: task.data.session_id })}`}>在工作台查看会话</Link>
    </div>
    <section className="panel trace-roles" aria-label="角色执行记录"><h2 className="panel-title">角色执行记录</h2>{summary.roles.length === 0 ? <p className="resource-hint">当前事件未提供角色执行终态</p> : summary.roles.map((role) => <article key={role.eventId}><strong>{role.stage}</strong><span>{role.status} · attempt {role.attempt ?? "未提供"}</span><span>{role.durationMs === null ? "时长未采集" : `${role.durationMs.toFixed(1)} ms`}{role.measurement === "agent_run_including_tools" && " · 含工具执行"}</span></article>)}<p className="resource-hint">返回来源引用 {summary.sourceRefs.length} 条，完整来源与执行摘要见下方检查器。</p></section>
    <div className="trace-inspector"><TaskInspector key={taskId} task={task.data} taskId={taskId} events={summary.events} /></div>
  </section>;
}
