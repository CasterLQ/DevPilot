import type { z } from "zod";
import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import { ObservabilitySummarySchema, type InsightFilters, type InsightWindow } from "@/types/insights";

type Metadata = { project_id: string; window: { started_from: number | null; started_before: number | null } };

export async function readInsight<T extends Metadata>(path: string, schema: z.ZodType<T>, projectId: string, filters: InsightFilters, signal?: AbortSignal): Promise<T> {
  const params = new URLSearchParams({ project_id: projectId });
  for (const [name, value] of Object.entries(filters)) if (value !== undefined && value !== "") params.set(name, String(value));
  for (let attempt = 0; ; attempt++) {
    signal?.throwIfAborted();
    try {
      const raw = await apiJson<unknown>(`/api/proxy/devpilot/${path}?${params}`, { signal });
      const parsed = schema.safeParse(raw);
      if (!parsed.success) throw new ApiError(502, "聚合响应格式无效，请重新读取");
      const data = parsed.data;
      if (data.project_id !== projectId || data.window.started_from !== (filters.started_from ?? null) || data.window.started_before !== (filters.started_before ?? null)
        || (path === "observability/summary" && (data as T & { workflow_id: string | null }).workflow_id !== (filters.workflow_id || null))
        || ("recent_tasks" in data && Array.isArray(data.recent_tasks) && data.recent_tasks.some((task: { project_id: string }) => task.project_id !== projectId))) {
        throw new ApiError(409, "聚合范围已变化，请重新读取");
      }
      signal?.throwIfAborted();
      return data;
    } catch (error) {
      signal?.throwIfAborted();
      if (error instanceof ApiError && error.status === 409 && attempt === 0) continue;
      throw error;
    }
  }
}

export function getObservabilitySummary(projectId: string, filters: InsightFilters, signal?: AbortSignal) {
  return readInsight("observability/summary", ObservabilitySummarySchema, projectId, filters, signal);
}
export type { InsightWindow, InsightFilters };
