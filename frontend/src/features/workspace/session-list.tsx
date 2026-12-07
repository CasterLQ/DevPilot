"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { deleteSession, listSessions, type SessionSummary } from "@/services/history";
import { scopedQueryKey } from "@/stores/workspace-store";
import { ApiError } from "@/types/api";
import { useResourceBoundary } from "@/hooks/use-resource-boundary";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { ChevronLeft, ChevronRight, Plus, Trash2 } from "lucide-react";

export function SessionList({ userId, projectId, activeSessionId, onSelect, onRestore, onNew, busy, onAccessDenied, onRetryAccess, onDeleted }: { userId: string; projectId: string; activeSessionId?: string | null; onSelect: (sessionId: string, taskId: string) => void; onRestore: (id: string) => void; onNew: () => void; busy: boolean; onAccessDenied?: (message: string) => void; onRetryAccess?: () => void; onDeleted?: (sessionId: string) => void }) {
  const [offset, setOffset] = useState(0);
  const [restoreId, setRestoreId] = useState("");
  const [accessError, setAccessError] = useState<string | null>(null);
  const client = useQueryClient();
  const deletion = useResourceBoundary(userId, projectId, "conversation-delete");
  const [confirmDelete, setConfirmDelete] = useState<SessionSummary | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const history = useQuery({ queryKey: scopedQueryKey(userId, projectId, "sessions", offset), enabled: accessError === null, queryFn: async ({ signal }) => {
    try { return await listSessions(projectId, "", offset, signal); }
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
  async function removeConversation() {
    if (!confirmDelete) return;
    const selected = confirmDelete;
    const result = await deletion.run(async (signal) => {
      try { return await deleteSession(projectId, selected.session_id, signal); }
      catch (error) {
        if (!signal.aborted && error instanceof ApiError && [401, 403, 404].includes(error.status)) {
          setAccessError(error.message);
          setConfirmDelete(null);
          onAccessDenied?.(error.message);
        }
        throw error;
      }
    });
    if (!result) return;
    const sessionKey = scopedQueryKey(userId, projectId, "session", selected.session_id);
    await client.cancelQueries({ queryKey: sessionKey });
    client.removeQueries({ queryKey: sessionKey });
    if (!mounted.current) return;
    onDeleted?.(selected.session_id);
    setConfirmDelete(null);
    if (page && offset > 0 && page.items.length === 1) setOffset(Math.max(0, offset - page.limit));
    await client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "sessions") });
  }
  return <aside className="workspace-sessions panel" aria-label="会话列表"><div className="workspace-side-heading"><span>会话{page && <span className="session-count">{page.total}</span>}</span><span className="tiny-label" title={projectId}>{projectId}</span></div>
    <button className="button workspace-new" type="button" disabled={busy} onClick={onNew}><Plus size={15} />新会话</button>
    <div className="session-history-scroll" aria-label="历史会话">
    {history.isPending && !accessError && <p className="inspector-empty">正在读取授权历史…</p>}
    {(accessError || history.isError) && <div className="workspace-alert" role="alert"><span>{accessError ?? history.error?.message}</span><button className="text-link" type="button" onClick={() => { setAccessError(null); onRetryAccess?.(); void history.refetch(); }}>重试</button></div>}
    {page && <>
      {page.items.length === 0 && <p className="inspector-empty">当前项目没有会话。</p>}
      {page.items.map((item) => <div className="session-history-row" data-active={item.session_id === activeSessionId} key={item.session_id}>
        <button className="session-history-item" type="button" title={item.title} aria-current={item.session_id === activeSessionId ? "true" : undefined} disabled={busy || deletion.busy} onClick={() => onSelect(item.session_id, item.last_task_id)}><strong>{item.title === item.session_id && /^session-[0-9a-f]{8}-/i.test(item.title) ? `会话 ${item.title.slice(8, 16)}` : item.title}</strong><span title={new Date(item.updated_at * 1000).toLocaleString("zh-CN")}>{item.task_count} 轮 · {new Date(item.updated_at * 1000).toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false })}</span></button>
        <button className="icon-button session-delete" type="button" aria-label={`删除会话 ${item.title}`} title="删除会话" disabled={deletion.busy} onClick={() => setConfirmDelete(item)}><Trash2 size={14} /></button>
      </div>)}
      </>}
    </div>
    {page && <nav className="session-pagination" aria-label="会话分页"><button className="icon-button" type="button" aria-label="上一页" disabled={!offset || busy || deletion.busy} onClick={() => setOffset(Math.max(0, offset - page.limit))}><ChevronLeft size={16} /></button><span>第 {Math.floor(offset / page.limit) + 1} / {Math.max(1, Math.ceil(page.total / page.limit))} 页</span><button className="icon-button" type="button" aria-label="下一页" disabled={busy || deletion.busy || offset + page.items.length >= page.total} onClick={() => setOffset(offset + page.limit)}><ChevronRight size={16} /></button></nav>}
    <form className="restore-form" onSubmit={(event) => { event.preventDefault(); if (restoreId.trim()) onRestore(restoreId.trim()); }}><label className="form-label" htmlFor="restore-task">按任务 ID 恢复</label><div className="restore-row"><input id="restore-task" className="workspace-input" maxLength={128} placeholder="输入 task ID" value={restoreId} onChange={(event) => setRestoreId(event.target.value)} /><button className="text-link" type="submit" disabled={busy || !restoreId.trim()}>读取</button></div></form>
    <Dialog open={Boolean(confirmDelete)} onOpenChange={(open) => { if (!open && !deletion.busy) setConfirmDelete(null); }}>
      <DialogContent closeLabel="关闭删除确认">
        <DialogTitle>删除会话</DialogTitle>
        <DialogDescription>确认从历史列表删除此会话？删除后将关闭此会话的续聊入口。任务和报告保留在任务中心，执行中的任务继续运行。</DialogDescription>
        {confirmDelete && <p className="resource-hint">{confirmDelete.title} · {confirmDelete.task_count} 轮</p>}
        {deletion.operationError && <p role="alert" className="workspace-alert">{deletion.operationError}</p>}
        <div className="result-actions">
          <button className="button" type="button" disabled={deletion.busy} onClick={() => setConfirmDelete(null)}>取消</button>
          <button className="button button-reject" type="button" disabled={deletion.busy || Boolean(deletion.accessError)} onClick={() => void removeConversation()}>{deletion.busy ? "正在删除…" : "确认删除"}</button>
        </div>
      </DialogContent>
    </Dialog>
  </aside>;
}
