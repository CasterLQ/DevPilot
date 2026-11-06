"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useIdentity } from "@/hooks/use-identity";
import { resourceError, useResourceBoundary } from "@/hooks/use-resource-boundary";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { deleteKnowledge, getKnowledgeIndex, listKnowledge, readKnowledgeFile, reindexKnowledge, searchKnowledge, uploadKnowledge } from "@/services/knowledge";
import { ApiError, type ProjectAccess } from "@/types/api";
import type { KnowledgeDocument, KnowledgeSearch } from "@/types/knowledge";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";

export function KnowledgeCenter() {
  const identity = useIdentity();
  const selected = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find((item) => item.project_id === (selected ?? identity.data.projects[0]?.project_id));
  if (identity.isPending) return <p className="resource-state">正在检查知识权限…</p>;
  if (identity.isError) return <p className="workspace-alert" role="alert">{resourceError(identity.error)}</p>;
  if (!project) return <p className="resource-state">当前没有可访问项目</p>;
  if (!project.roles.some((role) => ["developer", "viewer"].includes(role))) return <p className="workspace-alert" role="alert">当前项目没有知识读取权限</p>;
  return <ScopedKnowledgeCenter key={`${identity.data.user_id}:${project.project_id}:${project.roles.join(",")}`} userId={identity.data.user_id} projectId={project.project_id} projects={identity.data.projects} canWrite={project.roles.includes("developer")} />;
}

function ScopedKnowledgeCenter({ userId, projectId, projects, canWrite }: { userId: string; projectId: string; projects: ProjectAccess[]; canWrite: boolean }) {
  const boundary = useResourceBoundary(userId, projectId, "knowledge");
  const client = useQueryClient();
  const fileInput = useRef<HTMLInputElement>(null);
  const fileReadVersion = useRef(0);
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState({ q: "", offset: 0 });
  const [file, setFile] = useState<{ filename: string; content: string } | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [query, setQuery] = useState("");
  const [searchResult, setSearchResult] = useState<KnowledgeSearch | null>(null);
  const [confirmation, setConfirmation] = useState<"reindex" | KnowledgeDocument | null>(null);
  const documents = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "knowledge", "documents", filter.q, filter.offset), enabled: !boundary.accessError,
    retry: (failures, error) => error instanceof ApiError && error.status === 409 && failures < 1, retryDelay: 1000,
    queryFn: async ({ signal }) => {
      try { return await listKnowledge(projectId, filter.q, filter.offset, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const index = useQuery<Awaited<ReturnType<typeof getKnowledgeIndex>>>({
    queryKey: scopedQueryKey(userId, projectId, "knowledge", "index"), enabled: !boundary.accessError,
    retry: (failures, error) => error instanceof ApiError && error.status === 409 && failures < 1, retryDelay: 1000,
    refetchInterval: (state) => !state.state.error && (boundary.busy && confirmation === "reindex" || state.state.data?.index_status === "indexing" || state.state.data?.job?.status === "running") ? 2000 : false,
    queryFn: async ({ signal }) => {
      try { return await getKnowledgeIndex(projectId, signal); }
      catch (error) { if (!signal.aborted) boundary.onError(error); throw error; }
    },
  });
  const jobId = index.data?.job?.job_id;
  const jobState = index.data?.job?.status;
  useEffect(() => {
    if (jobId && jobState !== "running") void client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "knowledge", "documents") });
  }, [client, jobId, jobState, projectId, userId]);
  const page = !documents.isError && !boundary.accessError ? documents.data : undefined;
  const state = !index.isError && !boundary.accessError ? index.data : undefined;
  const indexing = state?.index_status === "indexing" || state?.job?.status === "running";
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!file) return;
    setSearchResult(null); setNotice("");
    const result = await boundary.run((signal) => uploadKnowledge(projectId, file, signal));
    if (result) { setNotice(`已上传 ${result.filename}，文档状态 ${result.status}`); setFile(null); if (fileInput.current) fileInput.current.value = ""; }
  }
  async function confirm() {
    if (!confirmation) return;
    setSearchResult(null); setNotice("");
    const result = await boundary.run<{ index_status: string }>((signal) => confirmation === "reindex" ? reindexKnowledge(projectId, signal) : deleteKnowledge(projectId, confirmation.id, signal));
    if (result) { setConfirmation(null); setNotice("操作已返回，当前索引状态已重新读取"); }
  }
  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setSearchResult(null);
    const result = await boundary.run((signal) => searchKnowledge(projectId, query, signal));
    if (result) setSearchResult(result);
  }
  return <div className="page-stack">
    <div className="page-heading-row"><div><p className="eyebrow">PROJECT KNOWLEDGE</p><h1 className="page-title">知识管理</h1><p className="page-description">管理项目文档、索引与检索来源</p></div><button className="button" type="button" disabled={Boolean(boundary.accessError) || documents.isFetching || index.isFetching} onClick={() => { setSearchResult(null); void documents.refetch(); void index.refetch(); }}>刷新知识状态</button></div>
    <label className="resource-project">项目<select className="workspace-select" aria-label="知识项目" value={projectId} onChange={(event) => useWorkspaceStore.getState().selectProject(event.target.value)}>{projects.map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}</select></label>
    {boundary.accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{boundary.accessError}<button className="text-link" type="button" disabled={boundary.busy} onClick={() => { setSearchResult(null); setConfirmation(null); setNotice(""); void boundary.retryAccess((signal) => getKnowledgeIndex(projectId, signal)); }}>重新检查权限</button></div> : <>
      <section className="panel resource-index" aria-label="索引状态">
        <div className="resource-action-row"><h2 className="panel-title">项目索引 <span className="status-tag" data-testid="knowledge-index-state">{state?.index_status ?? "待读取"}</span></h2>{canWrite && <button className="button" type="button" disabled={boundary.busy || Boolean(indexing) || !state} onClick={() => setConfirmation("reindex")}>重建项目索引</button>}</div>
        {index.isError && <p className="workspace-alert" role="alert">{resourceError(index.error)}</p>}
        {state?.job ? <dl className="proposal-facts"><dt>最近作业</dt><dd><code>{state.job.job_id}</code></dd><dt>作业状态</dt><dd>{state.job.status}</dd><dt>操作用户</dt><dd>{state.job.actor_id}</dd><dt>文档数</dt><dd>{state.job.document_count}</dd><dt>开始时间</dt><dd>{new Date(state.job.started_at * 1000).toLocaleString("zh-CN")}</dd><dt>完成时间</dt><dd>{state.job.finished_at === null ? "尚未结束" : new Date(state.job.finished_at * 1000).toLocaleString("zh-CN")}</dd>{state.job.error_code && <><dt>错误代码</dt><dd>{state.job.error_code}</dd></>}</dl> : state ? <p className="resource-hint">当前没有持久索引作业记录</p> : null}
        <p className="resource-hint">上传和删除后可显式重建项目整体索引。超时后先刷新作业状态。</p>
      </section>
      {canWrite && <form className="panel resource-capture" onSubmit={upload}><label htmlFor="knowledge-file">上传项目文档</label><input ref={fileInput} id="knowledge-file" type="file" accept=".md,.txt" disabled={boundary.busy} onChange={async (event) => {
        const version = ++fileReadVersion.current;
        setFile(null); setFileError(null);
        const selectedFile = event.target.files?.[0];
        if (!selectedFile) return;
        try {
          const decoded = await readKnowledgeFile(selectedFile);
          if (version === fileReadVersion.current) setFile(decoded);
        } catch (error) { if (version === fileReadVersion.current) setFileError(resourceError(error)); }
      }} /><p className="resource-hint">UTF-8 MD/TXT，每份最多 64 KiB。上传后单独重建索引。</p>{fileError && <p role="alert" className="workspace-alert workspace-alert-error">{fileError}</p>}<button className="button button-primary" type="submit" disabled={!file || boundary.busy || Boolean(indexing)}>上传文档</button></form>}
      {notice && <p className="workspace-alert" role="status">{notice}</p>}
      {boundary.operationError && !confirmation && <p className="workspace-alert workspace-alert-error" role="alert">{boundary.operationError}</p>}
      <section className="panel" aria-label="知识文档列表"><form className="resource-filters" onSubmit={(event) => { event.preventDefault(); setFilter({ q, offset: 0 }); }}><input className="workspace-input" aria-label="搜索知识文档" maxLength={200} value={q} onChange={(event) => setQ(event.target.value)} placeholder="搜索文件名" /><button className="button" type="submit">搜索文档</button></form>
        {documents.isPending && <p className="resource-state">正在读取文档…</p>}{documents.isError && <p className="workspace-alert" role="alert">{resourceError(documents.error)}</p>}
        {page?.documents.length === 0 && <p className="resource-state">本页没有文档，共 {page.total} 份</p>}
        {page?.documents.map((document) => <article className="knowledge-document" key={document.id} aria-label={`文档 ${document.filename}`}><div><h3>{document.filename}</h3><p>{document.status} · {document.size_bytes} bytes · {new Date(document.updated_at * 1000).toLocaleString("zh-CN")}</p><details className="resource-provenance"><summary>文档标识与内容 Hash</summary><p><code>{document.id}</code></p><p><code>{document.content_hash}</code></p></details></div>{canWrite && <button className="text-link button-reject" type="button" disabled={boundary.busy || Boolean(indexing)} onClick={() => setConfirmation(document)}>删除文档</button>}</article>)}
        {page && <div className="governance-pagination resource-pagination"><button className="text-link" type="button" disabled={!filter.offset || documents.isFetching} onClick={() => setFilter({ ...filter, offset: Math.max(0, filter.offset - 20) })}>上一页</button><span>第 {Math.floor(filter.offset / 20) + 1} 页 · 共 {page.total} 份</span><button className="text-link" type="button" disabled={filter.offset + 20 >= page.total || documents.isFetching} onClick={() => setFilter({ ...filter, offset: filter.offset + 20 })}>下一页</button></div>}
      </section>
      <section className="panel resource-search" aria-label="知识检索测试"><h2 className="panel-title">检索测试</h2><form className="resource-filters" onSubmit={search}><input className="workspace-input" aria-label="检索问题" maxLength={500} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="输入项目知识问题" /><button className="button button-primary" type="submit" disabled={boundary.busy || Boolean(indexing) || !query.trim()}>检索测试</button></form>
        {searchResult && <><p className="resource-hint">本次返回 {searchResult.results.length} 个来源，索引状态 {searchResult.index_status}</p>{searchResult.results.map((result) => <article className="knowledge-result" key={result.evidence_id}><h3>{result.source}</h3><p>检索分数 {result.score}</p><pre className="report-text">{result.content}</pre><p><code>{result.evidence_id}</code></p><p><code>{result.content_hash}</code></p>{result.truncated && <p className="resource-hint">内容已截断</p>}</article>)}</>}
      </section>
      <Dialog open={Boolean(confirmation)} onOpenChange={(open) => { if (!open && !boundary.busy) setConfirmation(null); }}><DialogContent closeLabel="关闭知识确认"><DialogTitle>{confirmation === "reindex" ? "重建项目索引" : "删除知识文档"}</DialogTitle><DialogDescription>{confirmation === "reindex" ? "将重建当前项目全部文档的索引，可能需要等待。" : `确认删除 ${confirmation?.filename ?? ""}，之后需核对当前索引状态。`}</DialogDescription>
        {confirmation && confirmation !== "reindex" && <><p><code>{confirmation.content_hash}</code></p><p className="resource-hint">{confirmation.size_bytes} bytes</p></>}
        {boundary.operationError && <p className="workspace-alert workspace-alert-error" role="alert">{boundary.operationError}</p>}
        <div className="resource-action-row"><button className="button" type="button" disabled={boundary.busy} onClick={() => setConfirmation(null)}>返回</button><button className="button button-primary" type="button" disabled={boundary.busy || Boolean(indexing)} onClick={() => void confirm()}>{boundary.busy ? "正在提交…" : confirmation === "reindex" ? "确认重建" : "确认删除文档"}</button></div>
      </DialogContent></Dialog>
    </>}
  </div>;
}
