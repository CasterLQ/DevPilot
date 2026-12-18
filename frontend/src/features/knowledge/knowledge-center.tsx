"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Upload } from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import {
  resourceError,
  useResourceBoundary,
} from "@/hooks/use-resource-boundary";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import {
  KNOWLEDGE_UPLOAD_ACCEPT,
  getKnowledgeDocument,
  getKnowledgeIndex,
  getKnowledgeJob,
  listKnowledge,
  readKnowledgeFile,
  searchKnowledge,
  submitKnowledge,
} from "@/services/knowledge";
import { ApiError } from "@/types/api";
import { projectPermissions } from "@/types/identity";
import type { KnowledgeOperation, KnowledgeSearch } from "@/types/knowledge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";

export function KnowledgeCenter() {
  const identity = useIdentity();
  const selected = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find(
    (item) => item.project_id === selected,
  );
  if (identity.isPending)
    return <p className="resource-state">正在读取知识权限…</p>;
  if (identity.isError)
    return <p role="alert">{resourceError(identity.error)}</p>;
  if (!project || !projectPermissions(identity.data, selected).knowledge)
    return <p role="alert">当前项目没有知识读取权限</p>;
  return (
    <ScopedKnowledgeCenter
      key={`${identity.data.tenant_id}:${identity.data.user_id}:${project.project_id}:${project.role}`}
      userId={identity.data.user_id}
      projectId={project.project_id}
      tenantId={identity.data.tenant_id}
      canWrite={projectPermissions(identity.data, selected).editKnowledge}
    />
  );
}

function ScopedKnowledgeCenter({
  userId,
  projectId,
  tenantId,
  canWrite,
}: {
  userId: string;
  projectId: string;
  tenantId: string;
  canWrite: boolean;
}) {
  const boundary = useResourceBoundary(userId, projectId, "knowledge");
  const client = useQueryClient();
  const storageKey = `devpilot:knowledge-job:${JSON.stringify([tenantId, userId, projectId])}`;
  const [jobId, setJobId] = useState(() => {
    try {
      return sessionStorage.getItem(storageKey) ?? "";
    } catch {
      return "";
    }
  });
  const [offset, setOffset] = useState(0);
  const [file, setFile] = useState<{
    filename: string;
    content: string;
    sizeBytes: number;
  } | null>(null);
  const [readingFile, setReadingFile] = useState(false);
  const [fileError, setFileError] = useState("");
  const [pending, setPending] = useState<{
    operation: KnowledgeOperation;
    key: string;
  } | null>(null);
  const [confirmation, setConfirmation] = useState<KnowledgeOperation | null>(
    null,
  );
  const [preview, setPreview] = useState<Awaited<
    ReturnType<typeof getKnowledgeDocument>
  > | null>(null);
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<KnowledgeSearch | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const fileRead = useRef(0);
  useEffect(
    () => () => {
      fileRead.current++;
    },
    [],
  );
  async function read<T>(action: () => Promise<T>, signal: AbortSignal) {
    try {
      return await action();
    } catch (error) {
      if (!signal.aborted) boundary.onError(error);
      throw error;
    }
  }
  const documents = useQuery({
    queryKey: scopedQueryKey(
      userId,
      projectId,
      "knowledge",
      "documents",
      offset,
    ),
    enabled: !boundary.accessError,
    retry: false,
    queryFn: ({ signal }) =>
      read(() => listKnowledge(projectId, offset, signal), signal),
  });
  const index = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "knowledge", "index"),
    enabled: !boundary.accessError,
    retry: false,
    queryFn: ({ signal }) =>
      read(() => getKnowledgeIndex(projectId, signal), signal),
    refetchInterval: (state) =>
      !state.state.error &&
      state.state.data?.jobs.some((job) =>
        ["PENDING", "RUNNING"].includes(job.status),
      )
        ? 2000
        : false,
  });
  const job = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "knowledge", "job", jobId),
    enabled: Boolean(jobId) && !boundary.accessError,
    retry: false,
    queryFn: ({ signal }) =>
      read(() => getKnowledgeJob(projectId, jobId, signal), signal),
    refetchInterval: (state) =>
      !state.state.error &&
      ["PENDING", "RUNNING"].includes(state.state.data?.status ?? "")
        ? 2000
        : false,
  });
  const jobStatus = job.data?.status;
  useEffect(() => {
    if (jobStatus === "SUCCEEDED" || jobStatus === "FAILED") {
      void client.invalidateQueries({
        queryKey: scopedQueryKey(userId, projectId, "knowledge", "documents"),
      });
      void client.invalidateQueries({
        queryKey: scopedQueryKey(userId, projectId, "knowledge", "index"),
      });
    }
  }, [client, userId, projectId, jobId, jobStatus]);
  const active =
    index.data?.jobs.some((item) =>
      ["PENDING", "RUNNING"].includes(item.status),
    ) || ["PENDING", "RUNNING"].includes(jobStatus ?? "");
  const blocked = index.data?.blocked === true;
  const disabled =
    boundary.busy ||
    Boolean(active) ||
    Boolean(pending) ||
    !index.data ||
    index.isError;
  const uploadReason = index.isError
    ? "无法读取索引状态，请点击“刷新知识状态”后重试。"
    : !index.data
      ? "正在读取索引状态，完成后可上传。"
      : blocked
        ? "文档变更尚未发布，请核对作业并重建索引后上传。"
        : active
          ? "当前项目有文档作业正在处理，完成后可上传。"
          : boundary.busy
            ? "正在处理当前操作，请稍候。"
            : pending
              ? "上次提交结果尚未确认，请先核对本次操作。"
              : "";
  function chooseFile() {
    if (!fileInput.current) return;
    fileInput.current.value = "";
    fileInput.current.click();
  }
  let uploadButtonText = file ? "上传文档" : "选择文档";
  if (active) uploadButtonText = "正在建立索引…";
  if (readingFile) uploadButtonText = "正在读取文件…";
  if (boundary.busy) uploadButtonText = "正在处理…";
  async function execute(intent: NonNullable<typeof pending>) {
    setResult(null);
    setPending(intent);
    const accepted = await boundary.run(async (signal) => {
      try {
        return await submitKnowledge(
          projectId,
          intent.operation,
          intent.key,
          signal,
        );
      } catch (error) {
        if (!signal.aborted && error instanceof ApiError && error.status < 500)
          setPending(null);
        throw error;
      }
    });
    if (accepted) {
      client.setQueryData(
        scopedQueryKey(userId, projectId, "knowledge", "job", accepted.job_id),
        accepted,
      );
      setJobId(accepted.job_id);
      try {
        sessionStorage.setItem(storageKey, accepted.job_id);
      } catch {
        /* Current-page polling remains available. */
      }
      setPending(null);
      setConfirmation(null);
      setPreview(null);
      if (intent.operation.action === "UPLOAD") {
        setFile(null);
        if (fileInput.current) fileInput.current.value = "";
      }
    }
  }
  async function search(event: FormEvent) {
    event.preventDefault();
    setResult(null);
    const response = await boundary.run((signal) =>
      searchKnowledge(projectId, query, signal),
    );
    if (response) setResult(response);
  }
  return (
    <div className="page-stack">
      <div className="page-heading-row">
        <div>
          <h1 className="page-title">知识管理</h1>
          <p className="page-description">
            {projectId} · 文档、发布作业与检索来源
          </p>
        </div>
        <button
          className="button"
          onClick={() => {
            setResult(null);
            void client.invalidateQueries({
              queryKey: scopedQueryKey(userId, projectId, "knowledge"),
            });
          }}
        >
          刷新知识状态
        </button>
      </div>
      {boundary.accessError ? (
        <p role="alert" className="workspace-alert">
          {boundary.accessError}
          <button
            className="text-link"
            onClick={() =>
              void boundary.retryAccess((signal) =>
                getKnowledgeIndex(projectId, signal),
              )
            }
          >
            重新检查权限
          </button>
        </p>
      ) : (
        <>
          <section className="panel settings-section" aria-label="索引状态">
            <div className="resource-action-row">
              <h2 className="panel-title">
                项目索引{" "}
                <span
                  data-testid="knowledge-index-state"
                  className="status-tag"
                >
                  {index.isError
                    ? "读取失败"
                    : blocked
                      ? "项目阻塞"
                      : active
                        ? "作业进行中"
                        : index.data?.knowledge_version
                          ? "已发布"
                          : "待读取"}
                </span>
              </h2>
              {canWrite && (
                <button
                  className="button"
                  disabled={disabled}
                  onClick={() => setConfirmation({ action: "REINDEX" })}
                >
                  重建项目索引
                </button>
              )}
            </div>
            {index.isError && <p role="alert">{resourceError(index.error)}</p>}
            {index.data && (
              <p className="resource-hint">
                配置版本 {index.data.config_version} · 知识版本{" "}
                {index.data.knowledge_version || "未发布"}
              </p>
            )}
            {blocked && (
              <p role="alert" className="workspace-alert">
                文档变更尚未发布，项目暂时阻塞。请核对作业结果，修复后重建索引。
              </p>
            )}
            {job.data && (
              <p role="status" data-testid="knowledge-job-state">
                本次作业 {job.data.action} · {job.data.status} · 版本{" "}
                {job.data.base_version} → {job.data.target_version}
                {job.data.error_code && ` · ${job.data.error_code}`}
              </p>
            )}
            {job.isError && <p role="alert">{resourceError(job.error)}</p>}
            <details>
              <summary>最近发布作业</summary>
              {index.data?.jobs.map((item) => (
                <p className="resource-hint" key={item.job_id}>
                  {item.job_id} · {item.action} · {item.status}
                  {item.error_code && ` · ${item.error_code}`}
                </p>
              ))}
            </details>
          </section>
          {pending && !boundary.busy && (
            <p className="workspace-alert" role="alert">
              提交结果尚未确认。
              <button
                className="text-link"
                onClick={() => void execute(pending)}
              >
                核对本次操作
              </button>
            </p>
          )}
          {boundary.operationError && (
            <p className="workspace-alert" role="alert">
              {boundary.operationError}
            </p>
          )}
          {canWrite && (
            <form
              className="panel resource-capture"
              onSubmit={(event) => {
                event.preventDefault();
                if (file && !disabled && !blocked && !readingFile)
                  void execute({
                    operation: {
                      action: "UPLOAD",
                      filename: file.filename,
                      content: file.content,
                    },
                    key: crypto.randomUUID(),
                  });
              }}
            >
              <h2 className="panel-title">上传项目文档</h2>
              <input
                id="knowledge-file"
                aria-label="上传项目文档"
                ref={fileInput}
                type="file"
                hidden
                accept={KNOWLEDGE_UPLOAD_ACCEPT}
                disabled={disabled || blocked}
                onChange={async (event) => {
                  const version = ++fileRead.current;
                  const selected = event.target.files?.[0];
                  setFile(null);
                  setFileError("");
                  setReadingFile(false);
                  if (!selected) return;
                  setReadingFile(true);
                  try {
                    const value = await readKnowledgeFile(selected);
                    if (fileRead.current === version) {
                      setFile({ ...value, sizeBytes: selected.size });
                    }
                  } catch (error) {
                    if (fileRead.current === version)
                      setFileError(
                        error instanceof Error ? error.message : "文件读取失败",
                      );
                  } finally {
                    if (fileRead.current === version) setReadingFile(false);
                  }
                }}
              />
              {file && (
                <div className="knowledge-selected-file" role="status">
                  <FileText size={22} aria-hidden="true" />
                  <div className="knowledge-selected-file-copy">
                    <strong>{file.filename}</strong>
                    <span>
                      {(file.sizeBytes / 1024).toLocaleString("zh-CN", { maximumFractionDigits: 1 })} KiB · 待上传
                    </span>
                  </div>
                  <button
                    type="button"
                    className="text-link"
                    disabled={disabled || blocked || readingFile}
                    onClick={chooseFile}
                  >
                    重新选择
                  </button>
                </div>
              )}
              <p className="resource-hint" id="knowledge-upload-help">
                支持 UTF-8 编码的 Markdown（.md）、TXT 及常见源码/配置文件（.py/.java/.ts/.js/.go/.sql/.yaml/.json 等），每份最多 3 MiB。上传后自动建立索引。
              </p>
              {readingFile && <p className="resource-hint" role="status">正在读取并校验文件…</p>}
              {fileError && <p role="alert">{fileError}</p>}
              {uploadReason && <p className="resource-hint" id="knowledge-upload-reason">{uploadReason}</p>}
              <button
                className="button button-primary knowledge-upload-primary"
                type={file ? "submit" : "button"}
                disabled={disabled || blocked || readingFile}
                aria-describedby={uploadReason ? "knowledge-upload-reason" : "knowledge-upload-help"}
                onClick={() => {
                  if (!file) chooseFile();
                }}
              >
                <Upload size={17} aria-hidden="true" />
                {uploadButtonText}
              </button>
            </form>
          )}
          <section className="panel settings-section" aria-label="知识文档列表">
            <h2 className="panel-title">已发布文档</h2>
            {documents.isPending && <p>正在读取文档…</p>}
            {documents.isError && (
              <p role="alert">{resourceError(documents.error)}</p>
            )}
            {!documents.isError &&
              documents.data?.documents.map((document) => (
                <article
                  className="knowledge-document"
                  key={document.filename}
                  aria-label={`文档 ${document.filename}`}
                >
                  <div>
                    <h3>{document.filename}</h3>
                    <p>{document.size_bytes} bytes</p>
                    <details>
                      <summary>内容 Hash</summary>
                      <code>{document.content_hash}</code>
                    </details>
                  </div>
                  <div className="result-actions">
                    <button
                      className="text-link"
                      disabled={boundary.busy}
                      onClick={async () => {
                        const content = await boundary.run((signal) =>
                          getKnowledgeDocument(
                            projectId,
                            document.filename,
                            signal,
                          ),
                        );
                        if (content) setPreview(content);
                      }}
                    >
                      查看内容
                    </button>
                    {canWrite && (
                      <button
                        className="text-link button-reject"
                        disabled={disabled || blocked}
                        onClick={() =>
                          setConfirmation({
                            action: "DELETE",
                            filename: document.filename,
                          })
                        }
                      >
                        删除文档
                      </button>
                    )}
                  </div>
                </article>
              ))}
            {documents.data?.total === 0 && (
              <p className="resource-state">当前没有文档。</p>
            )}
            {documents.data && (
              <div className="resource-action-row">
                <button
                  className="button"
                  disabled={!offset || documents.isFetching}
                  onClick={() => setOffset(Math.max(0, offset - 20))}
                >
                  上一页
                </button>
                <span>共 {documents.data.total} 份</span>
                <button
                  className="button"
                  disabled={
                    offset + 20 >= documents.data.total || documents.isFetching
                  }
                  onClick={() => setOffset(offset + 20)}
                >
                  下一页
                </button>
              </div>
            )}
          </section>
          <section className="panel settings-section" aria-label="知识检索">
            <h2 className="panel-title">检索测试</h2>
            <form className="resource-filters" onSubmit={search}>
              <input
                className="workspace-input"
                aria-label="检索问题"
                value={query}
                maxLength={500}
                onChange={(event) => setQuery(event.target.value)}
              />
              <button
                className="button button-primary"
                disabled={
                  boundary.busy ||
                  blocked ||
                  Boolean(active) ||
                  !query.trim() ||
                  index.isError ||
                  !index.data
                }
              >
                检索测试
              </button>
            </form>
            {result && (
              <>
                <p>本次返回 {result.items.length} 个来源</p>
                {result.items.map((item) => (
                  <article className="knowledge-result" key={item.evidence_id}>
                    <h3>{item.source}</h3>
                    <p>
                      检索分数 {item.score}
                      {item.retrieval_method && ` · ${item.retrieval_method}`}
                    </p>
                    <pre className="report-text">{item.content}</pre>
                    <code>{item.evidence_id}</code>
                  </article>
                ))}
              </>
            )}
          </section>
          <Dialog
            open={Boolean(confirmation || preview)}
            onOpenChange={(open) => {
              if (!open && !boundary.busy) {
                setConfirmation(null);
                setPreview(null);
              }
            }}
          >
            <DialogContent closeLabel="关闭知识确认">
              <DialogTitle>
                {preview
                  ? preview.filename
                  : confirmation?.action === "DELETE"
                    ? "删除知识文档"
                    : "重建项目索引"}
              </DialogTitle>
              <DialogDescription>
                {preview
                  ? "当前发布的文档内容"
                  : confirmation?.action === "DELETE"
                    ? `删除 ${confirmation.filename} 后，项目在发布完成前阻塞。`
                    : "提交重建作业，完成后发布新知识版本。"}
              </DialogDescription>
              {preview && <pre className="report-text">{preview.content}</pre>}
              {boundary.operationError && (
                <p className="workspace-alert" role="alert">
                  {boundary.operationError}
                </p>
              )}
              {pending && !boundary.busy && (
                <button
                  className="button"
                  onClick={() => void execute(pending)}
                >
                  核对本次操作
                </button>
              )}
              <div className="resource-action-row">
                <button
                  className="button"
                  disabled={boundary.busy}
                  onClick={() => {
                    setConfirmation(null);
                    setPreview(null);
                  }}
                >
                  返回
                </button>
                {confirmation && (
                  <button
                    className="button button-primary"
                    disabled={boundary.busy || Boolean(pending)}
                    onClick={() =>
                      void execute({
                        operation: confirmation,
                        key: crypto.randomUUID(),
                      })
                    }
                  >
                    {confirmation.action === "DELETE"
                      ? "确认删除文档"
                      : "确认重建"}
                  </button>
                )}
              </div>
            </DialogContent>
          </Dialog>
        </>
      )}
    </div>
  );
}
