"use client";

import { useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { useIdentity } from "@/hooks/use-identity";
import {
  useResourceBoundary,
  resourceError,
} from "@/hooks/use-resource-boundary";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import {
  createMemory,
  deleteMemory,
  listMemories,
  updateMemory,
} from "@/services/memories";
import {
  editableMemory,
  type MemoryDraft,
  type MemoryRecord,
} from "@/types/memory";
import { projectPermissions } from "@/types/identity";
import { ApiError } from "@/types/api";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";

export function MemoryCenter() {
  const identity = useIdentity();
  const selected = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find(
    (item) => item.project_id === selected,
  );
  if (identity.isPending)
    return <p className="resource-state">正在读取记忆权限…</p>;
  if (identity.isError)
    return <p role="alert">{resourceError(identity.error)}</p>;
  if (!project || !projectPermissions(identity.data, selected).memory)
    return <p role="alert">当前项目没有记忆读取权限</p>;
  return (
    <ScopedMemoryCenter
      key={`${identity.data.tenant_id}:${identity.data.user_id}:${project.project_id}:${project.role}`}
      userId={identity.data.user_id}
      projectId={project.project_id}
      canWrite={projectPermissions(identity.data, selected).editMemory}
    />
  );
}
function ScopedMemoryCenter({
  userId,
  projectId,
  canWrite,
}: {
  userId: string;
  projectId: string;
  canWrite: boolean;
}) {
  const boundary = useResourceBoundary(userId, projectId, "memories");
  const [offset, setOffset] = useState(0);
  const [draft, setDraft] = useState<MemoryDraft>({
    kind: "project_fact",
    key: "",
    value: "",
    source_quote: "",
  });
  const [notice, setNotice] = useState("");
  const [selection, setSelection] = useState<{
    record: MemoryRecord;
    operation: "edit" | "delete";
  } | null>(null);
  const [value, setValue] = useState("");
  const [conflict, setConflict] = useState(false);
  const request = useRef<{ signature: string; id: string } | null>(null);
  const memories = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "memories", offset),
    enabled: !boundary.accessError,
    retry: false,
    queryFn: async ({ signal }) => {
      try {
        return await listMemories(projectId, { offset }, signal);
      } catch (error) {
        if (!signal.aborted) boundary.onError(error);
        throw error;
      }
    },
  });
  function requestId(payload: unknown) {
    const signature = JSON.stringify(payload);
    if (request.current?.signature !== signature)
      request.current = { signature, id: crypto.randomUUID() };
    return request.current.id;
  }
  async function create(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    const id = requestId(draft);
    const result = await boundary.run((signal) =>
      createMemory(projectId, draft, id, signal),
    );
    if (result) {
      request.current = null;
      setDraft({ ...draft, key: "", value: "", source_quote: "" });
      setNotice(`已保存 ${result.key} · v${result.version}`);
    }
  }
  async function confirm(event: FormEvent) {
    event.preventDefault();
    if (!selection || conflict) return;
    const id = requestId({
      operation: selection.operation,
      record: selection.record,
      value,
    });
    const result = await boundary.run(async (signal) => {
      try {
        return selection.operation === "edit"
          ? await updateMemory(projectId, selection.record, value, id, signal)
          : await deleteMemory(projectId, selection.record, id, signal);
      } catch (error) {
        if (
          !signal.aborted &&
          error instanceof ApiError &&
          error.status === 409
        )
          setConflict(true);
        throw error;
      }
    });
    if (result) {
      request.current = null;
      setSelection(null);
      setNotice(selection.operation === "edit" ? "记忆已更新" : "记忆已删除");
    }
  }
  async function loadLatest() {
    const page = await boundary.run((signal) =>
      listMemories(projectId, { offset }, signal),
    );
    if (!page || !selection) return;
    const latest = page.items.find((item) => item.id === selection.record.id);
    if (!latest) {
      setSelection(null);
      setNotice("本页已无该记忆，请核对列表与分页。");
      return;
    }
    setSelection({ ...selection, record: latest });
    setValue(latest.value);
    setConflict(false);
    request.current = null;
  }
  return (
    <div className="page-stack">
      <div className="page-heading-row">
        <div>
          <h1 className="page-title">记忆管理</h1>
          <p className="page-description">
            {projectId} · 个人偏好、项目事实与只读任务情景
          </p>
        </div>
        <button
          className="button"
          disabled={memories.isFetching || boundary.busy}
          onClick={() => void memories.refetch()}
        >
          刷新记忆
        </button>
      </div>
      {boundary.accessError ? (
        <p className="workspace-alert" role="alert">
          {boundary.accessError}
          <button
            className="text-link"
            onClick={() =>
              void boundary.retryAccess((signal) =>
                listMemories(projectId, { offset }, signal),
              )
            }
          >
            重新检查权限
          </button>
        </p>
      ) : (
        <>
          {canWrite && (
            <form className="panel resource-capture" onSubmit={create}>
              <label className="form-label">
                记忆类型
                <select
                  className="workspace-select"
                  aria-label="记忆类型"
                  disabled={boundary.busy}
                  value={draft.kind}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      kind: event.target.value as MemoryDraft["kind"],
                    })
                  }
                >
                  <option value="project_fact">项目事实</option>
                  <option value="user_preference">个人偏好</option>
                </select>
              </label>
              <label className="form-label">
                记忆名称
                <input
                  className="workspace-input"
                  aria-label="记忆名称"
                  disabled={boundary.busy}
                  value={draft.key}
                  required
                  maxLength={128}
                  onChange={(event) =>
                    setDraft({ ...draft, key: event.target.value })
                  }
                />
              </label>
              <label className="form-label">
                记忆内容
                <textarea
                  className="memory-editor"
                  aria-label="记忆内容"
                  disabled={boundary.busy}
                  required
                  maxLength={6000}
                  value={draft.value}
                  onChange={(event) =>
                    setDraft({ ...draft, value: event.target.value })
                  }
                />
              </label>
              <label className="form-label">
                原始陈述（可选）
                <textarea
                  className="memory-editor"
                  aria-label="原始陈述"
                  disabled={boundary.busy}
                  maxLength={2000}
                  value={draft.source_quote}
                  onChange={(event) =>
                    setDraft({ ...draft, source_quote: event.target.value })
                  }
                />
              </label>
              <div className="resource-action-row">
                <p>
                  {draft.kind === "user_preference"
                    ? "个人偏好在本人授权项目间可用。"
                    : "项目事实用于当前项目。"}
                </p>
                <button
                  className="button button-primary"
                  disabled={
                    boundary.busy || !draft.key.trim() || !draft.value.trim()
                  }
                >
                  保存记忆
                </button>
              </div>
            </form>
          )}
          {notice && (
            <p role="status" className="workspace-alert">
              {notice}
            </p>
          )}
          {boundary.operationError && !selection && (
            <p className="workspace-alert" role="alert">
              {boundary.operationError}
            </p>
          )}
          <section className="panel settings-section" aria-label="记忆列表">
            <h2 className="panel-title">可见记忆</h2>
            {memories.isPending && <p>正在读取记忆…</p>}
            {memories.isError && (
              <p role="alert">{resourceError(memories.error)}</p>
            )}
            {!memories.isError &&
              memories.data?.items.map((record) => (
                <article
                  className="memory-row"
                  aria-label={`记忆 ${record.key}`}
                  key={record.id}
                >
                  <div className="memory-main">
                    <div className="memory-title-row">
                      <strong>{record.key}</strong>
                      <span className="status-tag">{record.kind}</span>
                      <span>
                        {record.scope} · v{record.version}
                      </span>
                    </div>
                    <p className="memory-value">{record.value}</p>
                    <details className="resource-provenance">
                      <summary>来源和修订信息</summary>
                      <p>
                        {record.source_type} · {record.source_ref}
                      </p>
                      <p>{record.source_quote}</p>
                      <p>
                        更新于{" "}
                        {new Date(record.updated_at * 1000).toLocaleString(
                          "zh-CN",
                        )}
                      </p>
                    </details>
                  </div>
                  {canWrite && editableMemory(record) ? (
                    <div className="memory-actions">
                      <button
                        className="text-link"
                        disabled={boundary.busy}
                        onClick={() => {
                          setConflict(false);
                          setSelection({ record, operation: "edit" });
                          setValue(record.value);
                        }}
                      >
                        编辑
                      </button>
                      <button
                        className="text-link button-reject"
                        disabled={boundary.busy}
                        onClick={() => {
                          setConflict(false);
                          setSelection({ record, operation: "delete" });
                        }}
                      >
                        删除
                      </button>
                    </div>
                  ) : (
                    !editableMemory(record) && (
                      <span className="tiny-label">只读记录</span>
                    )
                  )}
                </article>
              ))}
            {memories.data?.total === 0 && (
              <p className="resource-state">当前没有记忆。</p>
            )}
            {memories.data && (
              <div className="resource-action-row">
                <button
                  className="button"
                  disabled={!offset || memories.isFetching}
                  onClick={() => setOffset(Math.max(0, offset - 20))}
                >
                  上一页
                </button>
                <span>共 {memories.data.total} 条</span>
                <button
                  className="button"
                  disabled={
                    offset + 20 >= memories.data.total || memories.isFetching
                  }
                  onClick={() => setOffset(offset + 20)}
                >
                  下一页
                </button>
              </div>
            )}
          </section>
          <Dialog
            open={Boolean(selection)}
            onOpenChange={(open) => {
              if (!open && !boundary.busy) setSelection(null);
            }}
          >
            <DialogContent closeLabel="关闭记忆确认">
              <DialogTitle>
                {selection?.operation === "edit" ? "编辑记忆" : "删除记忆"}
              </DialogTitle>
              <DialogDescription>
                {selection?.record.key} · v{selection?.record.version}
              </DialogDescription>
              <form onSubmit={confirm}>
                <p className="memory-value">{selection?.record.value}</p>
                {selection?.operation === "edit" && (
                  <textarea
                    className="memory-editor"
                    aria-label="新的记忆内容"
                    maxLength={6000}
                    value={value}
                    onChange={(event) => setValue(event.target.value)}
                  />
                )}
                {boundary.operationError && (
                  <p className="workspace-alert" role="alert">
                    {boundary.operationError}
                  </p>
                )}
                {conflict && (
                  <p className="workspace-alert">
                    版本已变化，请读取最新内容后重新核对。
                    <button
                      className="text-link"
                      type="button"
                      disabled={boundary.busy}
                      onClick={() => void loadLatest()}
                    >
                      读取最新版本
                    </button>
                  </p>
                )}
                <div className="resource-action-row">
                  <button
                    className="button"
                    type="button"
                    disabled={boundary.busy}
                    onClick={() => setSelection(null)}
                  >
                    返回
                  </button>
                  <button
                    className="button button-primary"
                    disabled={
                      boundary.busy ||
                      conflict ||
                      (selection?.operation === "edit" && !value.trim())
                    }
                  >
                    {selection?.operation === "edit" ? "确认保存" : "确认删除"}
                  </button>
                </div>
              </form>
            </DialogContent>
          </Dialog>
        </>
      )}
    </div>
  );
}
