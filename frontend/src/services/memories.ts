import { z } from "zod";
import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import { MemoryRecordSchema, MemoryPageSchema, type MemoryFilters } from "@/types/memory";

const base = "/api/proxy/devpilot/memories";
export async function listMemories(projectId: string, filters: MemoryFilters = {}, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId, limit: "20", offset: String(filters.offset ?? 0) });
  for (const [key, value] of Object.entries(filters)) if (value !== undefined && key !== "offset" && value !== "") query.set(key, String(value));
  return MemoryPageSchema.parse(await apiJson<unknown>(`${base}?${query}`, { signal }));
}
export async function captureMemories(projectId: string, message: string, signal?: AbortSignal) {
  return z.object({ memories: z.array(MemoryRecordSchema) }).parse(await apiJson<unknown>(base, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId, message }), signal,
  }));
}
export async function updateMemory(projectId: string, id: string, value: string, signal?: AbortSignal) {
  const record = MemoryRecordSchema.parse(await apiJson<unknown>(`${base}/${encodeURIComponent(id)}`, {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId, value }), signal,
  }));
  if (record.id !== id) throw new ApiError(409, "记忆对象已变化，请重新读取");
  return record;
}
export async function deleteMemory(projectId: string, id: string, signal?: AbortSignal) {
  return z.object({ deleted: z.literal(true) }).parse(await apiJson<unknown>(`${base}/${encodeURIComponent(id)}?${new URLSearchParams({ project_id: projectId })}`, { method: "DELETE", signal }));
}
