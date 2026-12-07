import { ApiError, userMessageForStatus } from "@/types/api";
import { CurrentIdentitySchema } from "@/types/schemas";

export async function apiFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  init?.signal?.throwIfAborted();
  const method = (init?.method ?? (input instanceof Request ? input.method : "GET")).toUpperCase();
  const headers = new Headers(input instanceof Request ? input.headers : undefined);
  new Headers(init?.headers).forEach((value, name) => headers.set(name, value));
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrfResponse = await apiFetch("/api/session/csrf", { signal: init?.signal });
    if (!csrfResponse.ok) return csrfResponse;
    const csrf = await csrfResponse.json();
    init?.signal?.throwIfAborted();
    if (typeof csrf.token !== "string" || csrf.header_name !== "X-CSRF-TOKEN") throw new ApiError(502, "请求校验信息无效");
    headers.set(csrf.header_name, csrf.token);
  }
  const response = await fetch(input, { credentials: "same-origin", cache: "no-store", ...init, headers });
  init?.signal?.throwIfAborted();
  if (response.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new Event("devpilot:session-expired"));
  }
  return response;
}

export async function apiJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await apiFetch(input, init);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    init?.signal?.throwIfAborted();
    const code = typeof payload.code === "string" ? payload.code : undefined;
    const messages: Record<string, string> = {
      RESOURCE_JOB_ACTIVE: "项目已有进行中的资料作业，请等待其结束",
      RESOURCE_CHANGE_PENDING: "项目资料正在变更，发布后才能检索或提交新任务",
      DOCUMENT_EXISTS: "同名文档已存在，请选择新文件名",
      IDEMPOTENCY_CONFLICT: "本次请求标识已绑定其他内容，请重新核对操作",
      MEMORY_VERSION_CONFLICT: "记忆已被修改，请读取最新版本后决定",
      MEMORY_EXISTS: "该记忆已存在，请在列表中编辑",
      MEMORY_NOT_FOUND: "记忆已删除或当前不可见，请刷新列表",
    };
    throw new ApiError(response.status, code && messages[code] ? messages[code] : userMessageForStatus(response.status), undefined, code);
  }
  const data: T = await response.json();
  init?.signal?.throwIfAborted();
  return data;
}

export async function identityRequest(signal?: AbortSignal) {
  return CurrentIdentitySchema.parse(await apiJson<unknown>("/api/session/me", { signal }));
}
