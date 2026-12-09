import { z } from "zod";
import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import { getTask, listTasks } from "./tasks";

const ConversationPageSchema = z.object({
  items: z.array(z.object({ session_id: z.string().min(1), title: z.string().nullable().optional(), first_message: z.string().nullable().optional(), created_at: z.string(), task_count: z.number().int().nonnegative(), last_task_at: z.string().nullable() })),
  total: z.number().int().nonnegative(), limit: z.number().int().positive(), offset: z.number().int().nonnegative(),
});
export type SessionSummary = { session_id: string; project_id: string; title: string; updated_at: number; task_count: number; last_task_id: string };
export type SessionPage = { items: SessionSummary[]; total: number; limit: number; offset: number };

function firstMessageTitle(message: string) {
  const sentence = message.trim().replace(/^[#>*\s]+/u, "").split(/[\r\n。！？!?]|\.(?=\s|$)/u)[0];
  const text = sentence.replace(/^(?:你好[，,！!。\s]*|请(?:帮我|帮助我|协助我)?\s*|麻烦(?:你|帮我)?\s*)/u, "").replace(/\s+/gu, " ").trim();
  const characters = Array.from(text);
  return characters.length > 24 ? `${characters.slice(0, 24).join("")}…` : text;
}

async function conversationTitle(item: z.infer<typeof ConversationPageSchema>["items"][number], projectId: string, signal?: AbortSignal) {
  if (item.title?.trim()) return item.title.trim();
  if (item.first_message?.trim()) return firstMessageTitle(item.first_message) || item.session_id;
  if (!item.task_count) return item.session_id;
  // The existing task API orders newest first. Read the oldest user goal.
  let tasks = await listTasks(projectId, { session_id: item.session_id, limit: 1, offset: item.task_count - 1 }, signal);
  if (tasks.total && tasks.offset !== tasks.total - 1) {
    tasks = await listTasks(projectId, { session_id: item.session_id, limit: 1, offset: tasks.total - 1 }, signal);
  }
  const first = tasks.items[0];
  if (!first || tasks.offset !== tasks.total - 1) return item.session_id;
  if (first.session_id !== item.session_id) throw new ApiError(409, "任务与会话不匹配");
  return firstMessageTitle(first.summary ?? "") || item.session_id;
}

export async function deleteSession(projectId: string, sessionId: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId });
  const result = z.object({ deleted: z.literal(true), session_id: z.string(), project_id: z.string() }).parse(
    await apiJson<unknown>(`/api/proxy/v1/conversations/${encodeURIComponent(sessionId)}?${query}`, { method: "DELETE", headers: { "Content-Type": "application/json" }, body: "{}", signal }),
  );
  signal?.throwIfAborted();
  if (result.session_id !== sessionId || result.project_id !== projectId) throw new ApiError(409, "删除结果与当前会话不一致");
  return result;
}

export async function listSessions(projectId: string, search: string, offset: number, signal?: AbortSignal): Promise<{ available: true; page: SessionPage }> {
  if (search) throw new ApiError(422, "当前会话接口暂不支持关键词搜索");
  const query = new URLSearchParams({ project_id: projectId, limit: "8", offset: String(offset) });
  const page = ConversationPageSchema.parse(await apiJson<unknown>(`/api/proxy/v1/conversations?${query}`, { signal }));
  signal?.throwIfAborted();
  const items = await Promise.all(page.items.map(async (item) => ({
    ...item, project_id: projectId, title: await conversationTitle(item, projectId, signal), updated_at: Date.parse(item.last_task_at ?? item.created_at) / 1000, last_task_id: "",
  })));
  signal?.throwIfAborted();
  return { available: true, page: { ...page, items } };
}

export async function getSessionTurns(sessionId: string, projectId: string, offset: number, signal?: AbortSignal) {
  const page = await listTasks(projectId, { session_id: sessionId, limit: 20, offset }, signal);
  if (!page.total) throw new ApiError(404, "会话不存在或当前账号无权读取");
  const items = await Promise.all(page.items.map(async (item) => {
    const task = await getTask(item.task_id, projectId, signal);
    if (task.session_id !== sessionId) throw new ApiError(409, "任务与会话不匹配");
    task.started_at = item.started_at;
    return { task, user_message: item.summary || null };
  }));
  signal?.throwIfAborted();
  return { session_id: sessionId, project_id: projectId, items, total: page.total, limit: page.limit, offset: page.offset };
}
