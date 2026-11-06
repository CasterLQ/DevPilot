"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { listSessions } from "@/services/history";
import { scopedQueryKey } from "@/stores/workspace-store";
import { ApiError } from "@/types/api";

export function SessionList({ userId, projectId, onSelect, onRestore, onNew, busy, onAccessDenied, onRetryAccess }: { userId: string; projectId: string; onSelect: (sessionId: string, taskId: string) => void; onRestore: (id: string) => void; onNew: () => void; busy: boolean; onAccessDenied?: (message: string) => void; onRetryAccess?: () => void }) {
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [restoreId, setRestoreId] = useState("");
  const [accessError, setAccessError] = useState<string | null>(null);
  const client = useQueryClient();
  const history = useQuery({ queryKey: scopedQueryKey(userId, projectId, "sessions", search, offset), enabled: accessError === null, queryFn: async ({ signal }) => {
    try { return await listSessions(projectId, search, offset, signal); }
    catch (error) {
      if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
        setAccessError(error.message);
        onAccessDenied?.(error.message);
      }
      throw error;
    }
  }, retry: false });
  useEffect(() => { if (accessError) client.removeQueries({ queryKey: scopedQueryKey(userId, projectId, "sessions") }); }, [accessError, client, projectId, userId]);
  const page = !accessError && !history.isError && history.data?.available ? history.data.page : undefined;
  return <aside className="workspace-sessions panel" aria-label="会话列表"><div className="workspace-side-heading"><span>会话</span><span className="tiny-label">{projectId}</span></div>
    <button className="button workspace-new" type="button" disabled={busy} onClick={onNew}>＋ 新会话</button>
    {history.isPending && !accessError && <p className="inspector-empty">正在读取授权历史…</p>}
    {(accessError || history.isError) && <div className="workspace-alert" role="alert"><span>{accessError ?? history.error?.message}</span><button className="text-link" type="button" onClick={() => { setAccessError(null); onRetryAccess?.(); void history.refetch(); }}>重试</button></div>}
    {page && <><form onSubmit={(event) => { event.preventDefault(); setSearch(draft.trim()); setOffset(0); }} className="restore-row"><input aria-label="搜索历史会话" className="workspace-input" value={draft} maxLength={200} onChange={(event) => setDraft(event.target.value)} /><button className="text-link" type="submit">搜索</button></form>
      {page.items.length === 0 && <p className="inspector-empty">当前项目没有匹配的会话。</p>}
      {page.items.map((item) => <button className="session-history-item" key={item.session_id} disabled={busy} onClick={() => onSelect(item.session_id, item.last_task_id)}><strong>{item.title}</strong><span>{item.task_count} 轮 · {new Date(item.updated_at * 1000).toLocaleString("zh-CN")}</span></button>)}
      <div className="result-actions"><button className="text-link" disabled={!offset || busy} onClick={() => setOffset(Math.max(0, offset - page.limit))}>上一页</button><span>{page.total ? offset + 1 : 0} / {page.total}</span><button className="text-link" disabled={busy || offset + page.items.length >= page.total} onClick={() => setOffset(offset + page.limit)}>下一页</button></div></>}
    <form className="restore-form" onSubmit={(event) => { event.preventDefault(); if (restoreId.trim()) onRestore(restoreId.trim()); }}><label className="form-label" htmlFor="restore-task">按任务 ID 恢复</label><div className="restore-row"><input id="restore-task" className="workspace-input" maxLength={128} placeholder="输入 task ID" value={restoreId} onChange={(event) => setRestoreId(event.target.value)} /><button className="text-link" type="submit" disabled={busy || !restoreId.trim()}>读取</button></div></form>
  </aside>;
}
