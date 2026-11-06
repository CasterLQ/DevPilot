import { ApiError, userMessageForStatus, type CancelResponse, type ReconcileResult, type TaskEvent, type TaskView, type TaskFilters, type TaskPage } from "@/types/api";
import { decodeSseChunk, mapTaskEvent } from "./events";
import { apiFetch, apiJson } from "./api-client";
import { CancelResponseSchema, TaskPageSchema, TaskViewSchema } from "@/types/schemas";
import { parseActionPreview } from "./approvals";

export type TaskInput = { project_id: string; message: string; session_id?: string; stream: true };

async function readError(response: Response): Promise<never> {
  const retry = response.headers.get("Retry-After");
  const retryMs = retry ? (/^\d+$/.test(retry) ? Number(retry) * 1000 : Math.max(0, Date.parse(retry) - Date.now())) : undefined;
  throw new ApiError(response.status, response.status === 400 ? "事件游标无效，请重新读取任务" : userMessageForStatus(response.status), retryMs);
}

export function parseTaskView(value: unknown, scope?: { taskId: string; projectId: string }): TaskView {
  const raw = TaskViewSchema.parse(value) as TaskView;
  if (scope && (raw.task_id !== scope.taskId || raw.project_id !== scope.projectId)) {
    throw new ApiError(409, "任务作用域发生变化，请重新读取");
  }
  return { ...raw, events: raw.events.map(normalizeEvent).filter((event): event is TaskEvent => Boolean(event)) };
}

export async function listTasks(projectId: string, filters: TaskFilters = {}, signal?: AbortSignal): Promise<TaskPage> {
  const query = new URLSearchParams({ project_id: projectId, limit: String(filters.limit ?? 20), offset: String(filters.offset ?? 0) });
  for (const [name, value] of Object.entries(filters)) {
    if (value !== undefined) query.set(name, String(value));
  }
  const page = TaskPageSchema.parse(await apiJson<unknown>(`/api/proxy/devpilot/tasks?${query}`, { signal }));
  if (page.items.some((task) => task.project_id !== projectId)) throw new ApiError(409, "任务列表项目作用域不一致，请重新读取");
  return page;
}

export async function getTask(taskId: string, projectId: string, signal?: AbortSignal) {
  const response = await apiFetch(`/api/proxy/devpilot/tasks/${encodeURIComponent(taskId)}?project_id=${encodeURIComponent(projectId)}`, {
    credentials: "same-origin",
    cache: "no-store",
    signal,
  });
  if (!response.ok) return readError(response);
  const raw: unknown = await response.json();
  signal?.throwIfAborted();
  return parseTaskView(raw, { taskId, projectId });
}

function normalizeEvent(raw: TaskEvent) {
  return mapTaskEvent({
    id: raw.event_id,
    event: raw.event_type,
    data: JSON.stringify(raw),
  });
}

async function readEvents(
  response: Response,
  signal: AbortSignal,
  onEvent: (event: TaskEvent) => void,
  seen: Set<string>,
) {
  if (!response.ok) return readError(response);
  if (!response.headers.get("content-type")?.includes("text/event-stream")) throw new ApiError(502, "后端未返回事件流");
  if (!response.body) throw new ApiError(502, "未能建立执行事件流");

  const reader = response.body.getReader();
  const abort = () => { void reader.cancel().catch(() => undefined); };
  signal.addEventListener("abort", abort, { once: true });
  const decoder = new TextDecoder();
  let buffer = "";
  const dispatch = (chunk: string, final = false) => {
    const decoded = decodeSseChunk(chunk, final);
    for (const frame of decoded.frames) {
      const event = mapTaskEvent(frame);
      if (!event || seen.has(event.event_id)) continue;
      signal.throwIfAborted();
      seen.add(event.event_id);
      onEvent(event);
    }
    return decoded.remainder;
  };

  try {
    while (true) {
      signal.throwIfAborted();
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      if (buffer.length > 2 * 1024 * 1024) throw new ApiError(502, "事件帧超过读取上限");
      buffer = dispatch(buffer);
    }
    buffer += decoder.decode();
    dispatch(buffer, true);
  } finally {
    signal.removeEventListener("abort", abort);
    if (signal.aborted) await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function streamTask(
  input: TaskInput,
  signal: AbortSignal,
  onEvent: (event: TaskEvent) => void,
  onTaskId?: (taskId: string) => void,
  onReconnect?: (attempt: number) => void,
): Promise<{ taskId: string | null; result: TaskView | null }> {
  const response = await apiFetch("/api/proxy/devpilot/tasks", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(input),
    cache: "no-store",
    signal,
  });
  if (!response.ok) return readError(response);
  let taskId = response.headers.get("x-task-id");
  if (taskId) onTaskId?.(taskId);
  const seen = new Set<string>();
  let cursor: string | undefined;
  let cursorSequence = -1;
  const dispatch = (event: TaskEvent) => {
    if (!taskId) { taskId = event.task_id; onTaskId?.(taskId); }
    if (event.task_id !== taskId) return;
    if (event.sequence === undefined || event.sequence > cursorSequence) {
      cursor = event.event_id;
      cursorSequence = event.sequence ?? cursorSequence;
    }
    onEvent(event);
  };
  try {
    await readEvents(response, signal, dispatch, seen);
  } catch (error) {
    signal.throwIfAborted();
    if (!taskId || error instanceof ApiError && error.status < 500) throw error;
    // A bound task is recovered only through GET; the creation POST is never retried.
    return { taskId, result: await followTaskEvents(taskId, input.project_id, { signal, onEvent, cursor, seen, onReconnect }) };
  }
  signal.throwIfAborted();
  if (!taskId) return { taskId: null, result: null };
  let result: TaskView;
  try {
    result = await getTask(taskId, input.project_id, signal);
  } catch (error) {
    signal.throwIfAborted();
    if (!(error instanceof TypeError) && !(error instanceof ApiError && (error.status >= 500 || error.status === 429))) throw error;
    return { taskId, result: await followTaskEvents(taskId, input.project_id, { signal, onEvent, cursor, seen, onReconnect }) };
  }
  for (const event of result.events) if (!seen.has(event.event_id)) { seen.add(event.event_id); dispatch(event); }
  if (!shouldFollowTask(result)) return { taskId, result };
  return { taskId, result: await followTaskEvents(taskId, input.project_id, { signal, onEvent, cursor: result.cursor ?? cursor, seen, onReconnect }) };
}

export function shouldFollowTask(task: TaskView) {
  return !task.is_terminal && ["running", "recovering"].includes(task.lifecycle ?? task.status.toLowerCase());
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
  signal: AbortSignal;
  onEvent: (event: TaskEvent) => void;
  cursor?: string | null;
  seen?: Set<string>;
  onReconnect?: (attempt: number) => void;
};

export async function followTaskEvents(taskId: string, projectId: string, options: FollowOptions): Promise<TaskView> {
  const { signal, onEvent, onReconnect } = options;
  const seen = options.seen ?? new Set<string>();
  let cursor = options.cursor ?? undefined;
  let sequence = -1;
  for (let attempt = 0; attempt <= 5; attempt++) {
    signal.throwIfAborted();
    let retryAfter = 0;
    try {
      const task = await resumeTaskEvents(taskId, projectId, cursor, signal, (event) => {
        if (event.task_id !== taskId) return;
        if (event.sequence === undefined || event.sequence > sequence) {
          cursor = event.event_id;
          sequence = event.sequence ?? sequence;
        }
        onEvent(event);
      }, seen);
      signal.throwIfAborted();
      if (task.task_id !== taskId || task.project_id !== projectId) throw new ApiError(409, "任务作用域发生变化，请重新读取");
      for (const event of task.events) if (!seen.has(event.event_id)) { seen.add(event.event_id); onEvent(event); }
      cursor = task.cursor ?? cursor;
      if (!shouldFollowTask(task)) return task;
    } catch (error) {
      signal.throwIfAborted();
      if (error instanceof ApiError) {
        if (error.status < 500 && error.status !== 429) throw error;
        retryAfter = Number.isFinite(error.retryAfterMs) ? error.retryAfterMs! : 0;
      } else if (!(error instanceof TypeError)) {
        throw error;
      }
      if (attempt === 5) throw error;
    }
    if (attempt === 5) throw new ApiError(503, "自动重连已达上限，请手动恢复事件流");
    onReconnect?.(attempt + 1);
    await waitForRetry(Math.max(1000 * 2 ** attempt, retryAfter), signal);
  }
  throw new ApiError(503, "事件流未恢复");
}

export async function resumeTaskEvents(
  taskId: string,
  projectId: string,
  lastEventId: string | undefined,
  signal: AbortSignal,
  onEvent: (event: TaskEvent) => void,
  seen: Set<string>,
) {
  const query = new URLSearchParams({ project_id: projectId, follow: "true" });
  const headers = new Headers({ Accept: "text/event-stream" });
  if (lastEventId) headers.set("Last-Event-ID", lastEventId);
  const response = await apiFetch(`/api/proxy/devpilot/tasks/${encodeURIComponent(taskId)}/events?${query}`, {
    credentials: "same-origin",
    cache: "no-store",
    headers,
    signal,
  });
  await readEvents(response, signal, onEvent, seen);
  return await getTask(taskId, projectId, signal);
}

export async function resumeGovernedTask(taskId: string, projectId: string, signal?: AbortSignal) {
  const raw = await apiJson<unknown>(`/api/proxy/devpilot/tasks/${encodeURIComponent(taskId)}/resume?project_id=${encodeURIComponent(projectId)}`, { method: "POST", signal });
  return parseTaskView(raw, { taskId, projectId });
}

export async function cancelTask(taskId: string, projectId: string, signal?: AbortSignal) {
  const response = await apiFetch(`/api/proxy/devpilot/tasks/${encodeURIComponent(taskId)}/cancel?project_id=${encodeURIComponent(projectId)}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: "{}",
    cache: "no-store",
    signal,
  });
  if (!response.ok) return readError(response);
  const envelope = CancelResponseSchema.parse(await response.json()) as CancelResponse;
  signal?.throwIfAborted();
  return { ...envelope, task: parseTaskView(envelope.task, { taskId, projectId }) };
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
