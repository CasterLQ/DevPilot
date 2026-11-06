"use client";

import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useIdentity } from "@/hooks/use-identity";
import { useResourceBoundary, resourceError } from "@/hooks/use-resource-boundary";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { captureMemories, deleteMemory, listMemories, updateMemory } from "@/services/memories";
import type { MemoryFilters, MemoryRecord } from "@/types/memory";
import type { ProjectAccess } from "@/types/api";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";

export function MemoryCenter() {
  const identity = useIdentity();
  const selected = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find((item) => item.project_id === (selected ?? identity.data.projects[0]?.project_id));
  if (identity.isPending) return <p className="resource-state">正在检查记忆权限…</p>;
  if (identity.isError) return <p className="workspace-alert" role="alert">{resourceError(identity.error)}</p>;
  if (!project) return <p className="resource-state">当前没有可访问项目</p>;
  if (!project.roles.some((role) => ["developer", "viewer"].includes(role))) return <p className="workspace-alert" role="alert">当前项目没有记忆读取权限</p>;
  return <ScopedMemoryCenter key={`${identity.data.user_id}:${project.project_id}:${project.roles.join(",")}`} userId={identity.data.user_id} projectId={project.project_id} projects={identity.data.projects} canWrite={project.roles.includes("developer")} />;
}

function ScopedMemoryCenter({ userId, projectId, projects, canWrite }: { userId: string; projectId: string; projects: ProjectAccess[]; canWrite: boolean }) {
  const boundary = useResourceBoundary(userId, projectId, "memories");
  const [filters, setFilters] = useState<MemoryFilters>({ offset: 0 });
  const [q, setQ] = useState("");
  const [message, setMessage] = useState("");
  const [captured, setCaptured] = useState<MemoryRecord[] | null>(null);
  const [selection, setSelection] = useState<{ record: MemoryRecord; operation: "edit" | "delete" } | null>(null);
  const [value, setValue] = useState("");
  const memories = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "memories", JSON.stringify(filters)), enabled: !boundary.accessError, retry: false,
    queryFn: async ({ signal }) => {
      try { return await listMemories(projectId, filters, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const page = !memories.isError && !boundary.accessError ? memories.data : undefined;
  async function capture(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setCaptured(null);
    const result = await boundary.run((signal) => captureMemories(projectId, message, signal));
    if (result) { setCaptured(result.memories); setMessage(""); }
  }
  async function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selection) return;
    setCaptured(null);
    const result = await boundary.run<MemoryRecord | { deleted: true }>((signal) => selection.operation === "edit"
      ? updateMemory(projectId, selection.record.id, value, signal)
      : deleteMemory(projectId, selection.record.id, signal));
    if (result) setSelection(null);
  }
  return <div className="page-stack">
    <div className="page-heading-row"><div><p className="eyebrow">USER CONTEXT</p><h1 className="page-title">记忆管理</h1><p className="page-description">管理你的输出偏好和当前项目事实</p></div><button className="button" type="button" aria-label="刷新记忆" disabled={Boolean(boundary.accessError) || memories.isFetching} onClick={() => void memories.refetch()}>刷新记忆</button></div>
    <label className="resource-project">项目<select className="workspace-select" aria-label="记忆项目" value={projectId} onChange={(event) => useWorkspaceStore.getState().selectProject(event.target.value)}>{projects.map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}</select></label>
    {boundary.accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{boundary.accessError}<button className="text-link" type="button" disabled={boundary.busy} onClick={() => { setCaptured(null); setSelection(null); void boundary.retryAccess((signal) => listMemories(projectId, filters, signal)); }}>重新检查权限</button></div> : <>
      {canWrite && <form className="panel resource-capture" onSubmit={capture}><label htmlFor="memory-capture">要保存的记忆</label><textarea id="memory-capture" className="memory-editor" maxLength={8000} value={message} onChange={(event) => setMessage(event.target.value)} placeholder="例如，报告使用 Markdown，项目使用 FastAPI" /><div className="resource-action-row"><p>明确陈述需要保存的偏好或事实。</p><button className="button button-primary" type="submit" disabled={boundary.busy || !message.trim()}>保存记忆</button></div></form>}
      {captured && <div className="workspace-alert" role="status">{captured.length ? `本次已保存 ${captured.length} 条记忆` : "本次未提取出可保存记忆"}{captured.map((record) => <p key={record.id}>{record.key} · {record.value}</p>)}</div>}
      {boundary.operationError && !selection && <p className="workspace-alert workspace-alert-error" role="alert">{boundary.operationError}</p>}
      <section className="panel memory-panel" aria-label="记忆列表">
        <form className="resource-filters" onSubmit={(event) => { event.preventDefault(); setFilters({ ...filters, q, offset: 0 }); }}>
          <input className="workspace-input" aria-label="搜索记忆" maxLength={200} value={q} onChange={(event) => setQ(event.target.value)} placeholder="搜索名称或内容" />
          <select className="workspace-select" aria-label="记忆范围" value={filters.scope ?? ""} onChange={(event) => setFilters({ ...filters, scope: event.target.value as MemoryFilters["scope"] || undefined, offset: 0 })}><option value="">全部范围</option><option value="user">用户偏好</option><option value="project">项目事实</option></select>
          <select className="workspace-select" aria-label="记忆类型" value={filters.kind ?? ""} onChange={(event) => setFilters({ ...filters, kind: event.target.value as MemoryFilters["kind"] || undefined, offset: 0 })}><option value="">全部类型</option><option value="user_preference">user_preference</option><option value="project_fact">project_fact</option></select>
          <button className="button" type="submit">搜索</button>
        </form>
        {memories.isPending && <p className="resource-state">正在读取记忆…</p>}
        {memories.isError && <p className="workspace-alert workspace-alert-error" role="alert">{resourceError(memories.error)}</p>}
        {page?.memories.length === 0 && <p className="resource-state">本页没有记忆，共 {page.total} 条</p>}
        {page?.memories.map((record) => <article className="memory-row" key={record.id} aria-label={`记忆 ${record.key}`}>
          <div className="memory-main"><div className="memory-title-row"><strong>{record.key}</strong><span className="status-tag">{record.kind}</span><span className="memory-scope">{record.scope} · v{record.version}</span></div><p className="memory-value">{record.value}</p>
            <details className="resource-provenance"><summary>来源和修订信息</summary><dl className="proposal-facts"><dt>来源类型</dt><dd>{record.source_type}</dd><dt>来源标识</dt><dd><code>{record.source_ref}</code></dd><dt>原始陈述</dt><dd>{record.source_quote || "—"}</dd><dt>创建时间</dt><dd>{new Date(record.created_at * 1000).toLocaleString("zh-CN")}</dd><dt>更新时间</dt><dd>{new Date(record.updated_at * 1000).toLocaleString("zh-CN")}</dd><dt>有效期至</dt><dd>{record.expires_at === null ? "长期有效" : new Date(record.expires_at * 1000).toLocaleString("zh-CN")}</dd></dl></details>
          </div>
          {canWrite && <div className="memory-actions"><button className="text-link" type="button" disabled={boundary.busy} onClick={() => { setSelection({ record, operation: "edit" }); setValue(record.value); }}>编辑</button><button className="text-link button-reject" type="button" disabled={boundary.busy} onClick={() => setSelection({ record, operation: "delete" })}>删除</button></div>}
        </article>)}
        {page && <div className="governance-pagination resource-pagination"><button className="text-link" type="button" disabled={!filters.offset || memories.isFetching} onClick={() => setFilters({ ...filters, offset: Math.max(0, (filters.offset ?? 0) - 20) })}>上一页</button><span>第 {Math.floor((filters.offset ?? 0) / 20) + 1} 页 · 共 {page.total} 条</span><button className="text-link" type="button" disabled={(filters.offset ?? 0) + 20 >= page.total || memories.isFetching} onClick={() => setFilters({ ...filters, offset: (filters.offset ?? 0) + 20 })}>下一页</button></div>}
      </section>
      <Dialog open={Boolean(selection)} onOpenChange={(open) => { if (!open && !boundary.busy) setSelection(null); }}><DialogContent closeLabel="关闭记忆确认"><DialogTitle>{selection?.operation === "edit" ? "编辑记忆" : "删除记忆"}</DialogTitle><DialogDescription>核对 {selection?.record.key} 的 v{selection?.record.version} 内容。</DialogDescription><form onSubmit={confirm}>
        <p className="memory-value">{selection?.record.value}</p>
        {selection?.operation === "edit" ? <><textarea className="memory-editor" aria-label="新的记忆内容" maxLength={2000} value={value} onChange={(event) => setValue(event.target.value)} /><p className="resource-hint">保存会提交当前输入。并发编辑可能被后续保存覆盖。</p></> : <p className="resource-hint">确认删除这条记忆后，将重新读取列表。</p>}
        {boundary.operationError && <p className="workspace-alert workspace-alert-error" role="alert">{boundary.operationError}</p>}
        <div className="resource-action-row"><button className="button" type="button" disabled={boundary.busy} onClick={() => setSelection(null)}>返回</button><button className="button button-primary" type="submit" disabled={boundary.busy || selection?.operation === "edit" && (!value.trim() || value.length > 2000)}>{boundary.busy ? "正在提交…" : selection?.operation === "edit" ? "确认保存" : "确认删除"}</button></div>
      </form></DialogContent></Dialog>
    </>}
  </div>;
}
