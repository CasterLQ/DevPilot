import { ApiError, userMessageForStatus, type CancelResponse, type ReconcileResult, type TaskEvent, type TaskView, type TaskFilters, type TaskPage } from "@/types/api";
import { decodeSseChunk, mapTaskEvent } from "./events";
import { apiFetch, apiJson } from "./api-client";
import { TaskViewSchema } from "@/types/schemas";
import { ControlTaskPageSchema, ControlTaskSchema, type ControlTask } from "@/types/control-task";
import { parseActionPreview } from "./approvals";
import { useWorkspaceStore } from "@/stores/workspace-store";

export type TaskInput = { project_id: string; message: string; session_id?: string; stream?: true; idempotencyKey?: string };

async function readError(response: Response): Promise<never> {
  const payload = await response.json().catch(() => ({}));
  const code = typeof payload.code === "string" ? payload.code : "";
  const message = code === "RESOURCE_CHANGE_PENDING" ? "项目资料正在变更，发布完成后可提交任务"
    : code === "INVALID_EVENT_CURSOR" ? "事件游标无效，请重新读取任务"
    : response.status === 429 ? "请求或配额暂受限制，请查看当前额度后重试"
    : userMessageForStatus(response.status);
  const retryAfter = response.headers.get("Retry-After");
  const retryAfterMs = retryAfter === null ? undefined : /^\d+(\.\d+)?$/.test(retryAfter.trim())
    ? Number(retryAfter) * 1000 : Math.max(0, Date.parse(retryAfter) - Date.now());
  throw new ApiError(response.status, message, Number.isFinite(retryAfterMs) ? retryAfterMs : undefined, code);
}

function displayTask(task: ControlTask): TaskView {
  return {
    ...task, run_id: task.execution_id, status: task.lifecycle, native_status: task.lifecycle,
    is_terminal: ["SUCCEEDED", "FAILED", "CANCELLED"].includes(task.lifecycle),
    content: null, events: [],
  };
}

export function parseTaskView(value: unknown, scope?: { taskId: string; projectId: string }): TaskView {
  const task = ControlTaskSchema.safeParse(value);
  const result = task.success ? displayTask(task.data) : TaskViewSchema.parse(value) as TaskView;
  if (scope && (result.task_id !== scope.taskId || result.project_id !== scope.projectId)) throw new ApiError(409, "任务不属于当前项目");
  return result;
}

export async function listTasks(projectId: string, filters: TaskFilters = {}, signal?: AbortSignal): Promise<TaskPage> {
  const query = new URLSearchParams({ project_id: projectId, limit: String(filters.limit ?? 20), offset: String(filters.offset ?? 0) });
  if (filters.lifecycle) query.set("lifecycle", filters.lifecycle.toUpperCase());
  if (filters.session_id) query.set("session_id", filters.session_id);
  const page = ControlTaskPageSchema.parse(await apiJson<unknown>(`/api/proxy/v1/tasks?${query}`, { signal }));
  signal?.throwIfAborted();
  return { ...page, items: page.items.map((task) => ({
    ...task, run_id: task.execution_id, project_id: projectId, workflow_id: "analysis",
    status: task.lifecycle, started_at: Date.parse(task.created_at) / 1000, summary: task.goal,
  })) };
}

export async function getTask(taskId: string, projectId: string, signal?: AbortSignal) {
  const response = await apiFetch(`/api/proxy/v1/tasks/${encodeURIComponent(taskId)}`, { signal });
  if (!response.ok) return readError(response);
  const task = displayTask(ControlTaskSchema.parse(await response.json()));
  signal?.throwIfAborted();
  if (task.task_id !== taskId || task.project_id !== projectId) throw new ApiError(409, "任务不属于当前项目");
  if (task.report_ref) {
    const report = await apiFetch(`/api/proxy/v1/tasks/${encodeURIComponent(taskId)}/report`, { signal });
    if (!report.ok) return readError(report);
    const content = await report.json();
    signal?.throwIfAborted();
    if (!content || typeof content !== "object" || content.task_id !== taskId || content.project_id !== projectId || content.execution_id !== task.run_id) throw new ApiError(409, "报告与当前任务不匹配");
    task.content = content;
  }
  return task;
}

export function shouldFollowTask(task: TaskView) {
  return !task.is_terminal && ["QUEUED", "DISPATCHED", "RUNNING", "CANCEL_REQUESTED"].includes(task.lifecycle ?? "");
}

function waitForRetry(ms: number, signal: AbortSignal) {
  signal.throwIfAborted();
  return new Promise<void>((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(signal.reason ?? new DOMException("Aborted", "AbortError")); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, ms);
    signal.addEventListener("abort", abort, { once: true });
  });
}

type FollowOptions = {
  signal: AbortSignal; onEvent: (event: TaskEvent) => void; cursor?: string | null;
  seen?: Set<string>; onReconnect?: (attempt: number) => void;
};

async function readEvents(task: TaskView, projectId: string, cursor: string | undefined, options: FollowOptions) {
  const headers = new Headers({ Accept: "text/event-stream" });
  if (cursor) headers.set("Last-Event-ID", cursor);
  const response = await apiFetch(`/api/proxy/v1/tasks/${encodeURIComponent(task.task_id)}/stream`, { headers, signal: options.signal });
  if (!response.ok) return readError(response);
  if (!response.body || !response.headers.get("content-type")?.includes("text/event-stream")) throw new ApiError(502, "后端未返回有效事件流");
  const reader = response.body.getReader();
  const abort = () => { void reader.cancel().catch(() => undefined); };
  options.signal.addEventListener("abort", abort, { once: true });
  const decoder = new TextDecoder();
  let buffer = "";
  let terminal = false;
  function dispatch(final = false) {
    const decoded = decodeSseChunk(buffer, final);
    buffer = decoded.remainder;
    for (const frame of decoded.frames) {
      options.signal.throwIfAborted();
      if (frame.event !== "task.event") continue;
      const event = mapTaskEvent(frame);
      if (!event) throw new ApiError(502, "后端事件格式无效，请重新读取任务");
      const tenantId = useWorkspaceStore.getState().tenantId;
      if (event.task_id !== task.task_id || event.project_id !== projectId || tenantId && event.tenant_id !== tenantId) throw new ApiError(409, "事件不属于当前任务");
      if (options.seen?.has(event.event_id)) continue;
      options.seen?.add(event.event_id);
      options.onEvent(event);
      if (event.run_id === task.run_id && event.generation === task.generation && ["execution.finished.v1", "execution.failed.v1", "execution.cancelled.v1"].includes(String(event.message_type))) terminal = true;
    }
  }
  try {
    while (!terminal) {
      options.signal.throwIfAborted();
      const chunk = await reader.read();
      if (chunk.done) { buffer += decoder.decode(); dispatch(true); break; }
      buffer += decoder.decode(chunk.value, { stream: true });
      if (buffer.length > 2 * 1024 * 1024) throw new ApiError(502, "事件帧超过读取上限");
      dispatch();
    }
  } finally {
    options.signal.removeEventListener("abort", abort);
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function followTaskEvents(taskId: string, projectId: string, options: FollowOptions): Promise<TaskView> {
  let cursor = options.cursor ?? undefined;
  let sequence = -1;
  let failures = 0;
  let reconnects = 0;
  const seen = options.seen ?? new Set<string>();
  while (true) {
    options.signal.throwIfAborted();
    let retryAfterMs = 0;
    try {
      const task = await getTask(taskId, projectId, options.signal);
      await readEvents(task, projectId, cursor, { ...options, seen, onEvent: (event) => {
        if (event.sequence !== undefined && event.sequence > sequence) { cursor = event.event_id; sequence = event.sequence; }
        options.onEvent(event);
      } });
      options.signal.throwIfAborted();
      const current = await getTask(taskId, projectId, options.signal);
      current.cursor = cursor;
      if (!shouldFollowTask(current)) return current;
      failures = 0;
    } catch (error) {
      options.signal.throwIfAborted();
      const transient = error instanceof TypeError || error instanceof ApiError && [429, 502, 503, 504].includes(error.status);
      if (!transient || ++failures > 5) throw error;
      if (error instanceof ApiError) retryAfterMs = error.retryAfterMs ?? 0;
    }
    options.onReconnect?.(++reconnects);
    // A normal 25-second EOF is a continuation, and does not spend error retries.
    await waitForRetry(failures ? Math.max(retryAfterMs, Math.min(1000 * 2 ** (failures - 1), 8000)) : 500, options.signal);
  }
}

export async function streamTask(input: TaskInput, signal: AbortSignal, onEvent: (event: TaskEvent) => void,
  onTaskId?: (taskId: string, task?: TaskView) => void, onReconnect?: (attempt: number) => void): Promise<{ taskId: string; result: TaskView }> {
  const { project_id, message, session_id } = input;
  const response = await apiFetch("/api/proxy/v1/tasks", {
    method: "POST", headers: { "Content-Type": "application/json", "Idempotency-Key": input.idempotencyKey ?? crypto.randomUUID() },
    body: JSON.stringify({ project_id, message, ...(session_id ? { session_id } : {}) }), signal,
  });
  if (!response.ok) return readError(response);
  const task = displayTask(ControlTaskSchema.parse(await response.json()));
  signal.throwIfAborted();
  if (task.project_id !== project_id) throw new ApiError(409, "提交结果不属于当前项目");
  onTaskId?.(task.task_id, task);
  return { taskId: task.task_id, result: await followTaskEvents(task.task_id, project_id, { signal, onEvent, onReconnect }) };
}

export async function resumeTaskEvents(taskId: string, projectId: string, lastEventId: string | undefined, signal: AbortSignal, onEvent: (event: TaskEvent) => void, seen: Set<string>) {
  return followTaskEvents(taskId, projectId, { signal, onEvent, cursor: lastEventId, seen });
}

export async function resumeGovernedTask(taskId: string, projectId: string, signal?: AbortSignal) {
  const raw = await apiJson<unknown>(`/api/proxy/devpilot/tasks/${encodeURIComponent(taskId)}/resume?project_id=${encodeURIComponent(projectId)}`, { method: "POST", signal });
  return parseTaskView(raw, { taskId, projectId });
}

export async function cancelTask(taskId: string, projectId: string, signal?: AbortSignal) {
  const response = await apiFetch(`/api/proxy/v1/tasks/${encodeURIComponent(taskId)}/cancel`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: "{}",
    cache: "no-store",
    signal,
  });
  if (!response.ok) return readError(response);
  const task = displayTask(ControlTaskSchema.parse(await response.json()));
  signal?.throwIfAborted();
  if (task.project_id !== projectId || task.task_id !== taskId) throw new ApiError(409, "任务不属于当前项目");
  return { cancel_result: task.lifecycle === "CANCEL_REQUESTED" ? "requested" : "unchanged", task } as CancelResponse;
}

export async function reconcileTask(taskId: string, projectId: string, issueNumber?: number, signal?: AbortSignal): Promise<ReconcileResult> {
  const response = await apiFetch(`/api/proxy/devpilot/tasks/${encodeURIComponent(taskId)}/reconcile?project_id=${encodeURIComponent(projectId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(issueNumber === undefined ? {} : { issue_number: issueNumber }),
    signal,
  });
  if (!response.ok) return readError(response);
  const raw = await response.json() as Record<string, unknown>;
  signal?.throwIfAborted();
  if (typeof raw.task_id === "string" && typeof raw.run_id === "string" && typeof raw.session_id === "string") {
    return { kind: "task", task: parseTaskView(raw, { taskId, projectId }) };
  }
  return { kind: "approval_preview", preview: parseActionPreview(raw, { task_id: taskId, project_id: projectId }) };
}
