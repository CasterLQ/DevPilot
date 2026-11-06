import type { TaskFilters, TaskLifecycle } from "@/types/api";

export const taskLifecycles: Record<TaskLifecycle, string> = {
  pending: "待执行", running: "执行中", completed: "已完成", failed: "执行失败", cancelled: "已取消",
  paused: "已暂停", waiting_approval: "等待审批", recovering: "恢复执行中",
  cancel_requested: "正在取消", reconciliation_required: "需要核对",
};

export type TaskFilterDraft = { q: string; lifecycle: string; workflow_id: string; from: string; before: string };

function localInput(seconds: number | undefined) {
  if (seconds === undefined) return "";
  const date = new Date(seconds * 1000);
  if (!Number.isFinite(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, -1);
}

function validateFilters(filters: TaskFilters) {
  if ((filters.q?.length ?? 0) > 200) return "搜索内容最多 200 字符";
  if ((filters.workflow_id?.length ?? 0) > 128) return "工作流标识最多 128 字符";
  if (filters.lifecycle && !Object.hasOwn(taskLifecycles, filters.lifecycle)) return "任务状态无效，请重新选择";
  for (const value of [filters.started_from, filters.started_before]) {
    if (value !== undefined && (!Number.isFinite(value) || value < 0 || !Number.isFinite(new Date(value * 1000).getTime()))) return "创建时间无效";
  }
  if (filters.started_from !== undefined && filters.started_before !== undefined && filters.started_from >= filters.started_before) return "开始时间必须早于结束时间";
  return null;
}

export function taskFiltersFromDraft(draft: TaskFilterDraft) {
  const filters: TaskFilters = {
    q: draft.q || undefined, lifecycle: draft.lifecycle as TaskLifecycle || undefined,
    workflow_id: draft.workflow_id || undefined, limit: 20, offset: 0,
    started_from: draft.from ? new Date(draft.from).getTime() / 1000 : undefined,
    started_before: draft.before ? new Date(draft.before).getTime() / 1000 : undefined,
  };
  return { filters, error: validateFilters(filters) };
}

export function parseTaskLocation(params: URLSearchParams) {
  const filters: TaskFilters = {
    q: params.get("q") || undefined, lifecycle: params.get("lifecycle") as TaskLifecycle || undefined,
    workflow_id: params.get("workflow_id") || undefined, limit: 20,
    offset: params.has("offset") ? Number(params.get("offset")) : 0,
    started_from: params.has("started_from") ? Number(params.get("started_from")) : undefined,
    started_before: params.has("started_before") ? Number(params.get("started_before")) : undefined,
  };
  const taskId = params.get("task") ?? "";
  let error = validateFilters(filters);
  if (!Number.isSafeInteger(filters.offset) || filters.offset! < 0) error = "分页位置无效";
  if (taskId && !/^[a-zA-Z0-9_-]{1,128}$/.test(taskId)) error = "任务 ID 格式无效";
  return {
    filters, taskId, error,
    draft: { q: filters.q ?? "", lifecycle: filters.lifecycle ?? "", workflow_id: filters.workflow_id ?? "", from: localInput(filters.started_from), before: localInput(filters.started_before) },
  };
}

export function taskListUrl(projectId: string, filters: TaskFilters, taskId = "") {
  const params = new URLSearchParams({ project: projectId });
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "" && key !== "limit") params.set(key, String(value));
  }
  if (taskId) params.set("task", taskId);
  return `/tasks?${params}`;
}
