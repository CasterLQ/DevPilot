import type { InsightFilters } from "@/types/insights";

export function insightSelection(params: URLSearchParams, anchor: number, workflow = false) {
  const range = params.get("range") ?? (params.has("started_from") || params.has("started_before") ? "custom" : "7");
  const filters: InsightFilters = {};
  let error: string | null = ["0", "1", "7", "30", "custom"].includes(range) ? null : "时间范围无效，请重新选择";
  if (params.has("started_from") || params.has("started_before")) {
    for (const key of ["started_from", "started_before"] as const) {
      if (params.has(key)) filters[key] = Number(params.get(key));
    }
  } else if (["1", "7", "30"].includes(range)) {
    filters.started_from = Math.max(0, anchor - Number(range) * 86400);
    filters.started_before = anchor;
  }
  if (workflow && params.get("workflow_id")) filters.workflow_id = params.get("workflow_id")!;
  if (Object.values(filters).some((value) => typeof value === "number" && (!Number.isFinite(value) || value < 0))) error = "创建时间无效";
  if (filters.started_from !== undefined && filters.started_before !== undefined && filters.started_from >= filters.started_before) error = "开始时间必须早于结束时间";
  if ((filters.workflow_id?.length ?? 0) > 128) error = "工作流标识最多128字符";
  return { filters, range, error };
}

export function applyInsightFilters(params: URLSearchParams, filters: InsightFilters, range: string) {
  const next = new URLSearchParams(params);
  for (const key of ["started_from", "started_before", "workflow_id", "task", "offset"]) next.delete(key);
  for (const [key, value] of Object.entries(filters)) if (value !== undefined && value !== "") next.set(key, String(value));
  next.set("range", range);
  return next;
}

export function formatInsightTime(seconds: number, utc = false) {
  const date = new Date(seconds * 1000);
  if (!Number.isFinite(date.getTime())) return `Unix ${seconds} s`;
  return utc ? `${date.toISOString().slice(0, 19).replace("T", " ")} UTC` : date.toLocaleString("zh-CN");
}
export function localTimeInput(seconds?: number) {
  if (seconds === undefined) return "";
  const date = new Date(seconds * 1000);
  return Number.isFinite(date.getTime()) ? new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19) : "";
}
