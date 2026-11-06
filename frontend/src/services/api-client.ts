import { ApiError, userMessageForStatus } from "@/types/api";
import { CurrentIdentitySchema } from "@/types/schemas";

export async function apiFetch(input: RequestInfo | URL, init?: RequestInit) {
  init?.signal?.throwIfAborted();
  const response = await fetch(input, { credentials: "same-origin", cache: "no-store", ...init });
  init?.signal?.throwIfAborted();
  if (response.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new Event("devpilot:session-expired"));
  }
  return response;
}

export async function apiJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await apiFetch(input, init);
  if (!response.ok) throw new ApiError(response.status, userMessageForStatus(response.status));
  const data: T = await response.json();
  init?.signal?.throwIfAborted();
  return data;
}

export async function identityRequest() {
  return CurrentIdentitySchema.parse(await apiJson<unknown>("/api/session/me"));
}
