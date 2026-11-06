import { z } from "zod";
import { apiFetch, apiJson } from "./api-client";
import { ApiError, userMessageForStatus } from "@/types/api";
import { parseTaskView } from "./tasks";

const SessionSummarySchema = z.object({ session_id: z.string(), project_id: z.string(), title: z.string(), updated_at: z.number(), task_count: z.number(), last_task_id: z.string() });
const SessionPageSchema = z.object({ items: z.array(SessionSummarySchema), total: z.number().int().nonnegative(), limit: z.number().int().positive(), offset: z.number().int().nonnegative() });
export type SessionSummary = z.infer<typeof SessionSummarySchema>;
export type SessionPage = z.infer<typeof SessionPageSchema>;

export async function listSessions(projectId: string, search: string, offset: number, signal?: AbortSignal): Promise<{ available: true; page: SessionPage }> {
  const query = new URLSearchParams({ project_id: projectId, q: search, limit: "20", offset: String(offset) });
  const response = await apiFetch(`/api/proxy/devpilot/sessions?${query}`, { signal });
  if (!response.ok) throw new ApiError(response.status, userMessageForStatus(response.status));
  const page = SessionPageSchema.parse(await response.json());
  if (page.items.some((item) => item.project_id !== projectId)) throw new ApiError(409, "历史项目作用域不一致");
  return { available: true, page };
}

export async function getSessionTurns(sessionId: string, projectId: string, offset: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId, limit: "20", offset: String(offset) });
  const raw = z.object({ session_id: z.string(), project_id: z.string(), items: z.array(z.object({ task: z.unknown(), user_message: z.string().nullable() })), total: z.number(), limit: z.number(), offset: z.number() }).parse(
    await apiJson<unknown>(`/api/proxy/devpilot/sessions/${encodeURIComponent(sessionId)}?${query}`, { signal }),
  );
  const items = raw.items.map((item) => ({ task: parseTaskView(item.task), user_message: item.user_message }));
  if (raw.session_id !== sessionId || raw.project_id !== projectId || items.some((item) => item.task.session_id !== sessionId || item.task.project_id !== projectId)) throw new ApiError(409, "历史会话作用域不一致");
  return { ...raw, items };
}
