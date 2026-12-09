import { z } from "zod";
import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import {
  MemoryRecordSchema,
  MemoryPageSchema,
  type MemoryFilters,
  type MemoryDraft,
  type MemoryRecord,
} from "@/types/memory";
const base = "/api/proxy/v1/memory";
export async function listMemories(
  projectId: string,
  filters: MemoryFilters = {},
  signal?: AbortSignal,
) {
  return MemoryPageSchema.parse(
    await apiJson<unknown>(
      `${base}?${new URLSearchParams({ project_id: projectId, limit: "20", offset: String(filters.offset ?? 0) })}`,
      { signal },
    ),
  );
}
export async function createMemory(
  projectId: string,
  draft: MemoryDraft,
  requestId: string,
  signal?: AbortSignal,
) {
  return MemoryRecordSchema.parse(
    await apiJson<unknown>(base, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: projectId,
        request_id: requestId,
        ...draft,
        scope: draft.kind === "user_preference" ? "user" : "project",
      }),
      signal,
    }),
  );
}
export async function updateMemory(
  projectId: string,
  record: MemoryRecord,
  value: string,
  requestId: string,
  signal?: AbortSignal,
) {
  const result = MemoryRecordSchema.parse(
    await apiJson<unknown>(`${base}/${encodeURIComponent(record.id)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        project_id: projectId,
        request_id: requestId,
        expected_version: record.version,
        kind: record.kind,
        key: record.key,
        scope: record.scope,
        source_quote: record.source_quote,
        value,
      }),
      signal,
    }),
  );
  if (result.id !== record.id)
    throw new ApiError(409, "记忆对象已变化，请重新读取");
  return result;
}
export async function deleteMemory(
  projectId: string,
  record: MemoryRecord,
  requestId: string,
  signal?: AbortSignal,
) {
  const result = z
    .object({
      deleted: z.literal(true),
      memory_id: z.string(),
      version: z.number().int().positive(),
    })
    .parse(
      await apiJson<unknown>(`${base}/${encodeURIComponent(record.id)}`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          project_id: projectId,
          request_id: requestId,
          expected_version: record.version,
        }),
        signal,
      }),
    );
  if (result.memory_id !== record.id)
    throw new ApiError(409, "返回记忆与选择不一致");
  return result;
}
