import { listTasks } from "./tasks";
import { listApprovals } from "./approvals";
import type { TaskFilters } from "@/types/api";

export type InsightWindow = Pick<TaskFilters, "started_from" | "started_before">;

export async function getDashboard(projectId: string, window: InsightWindow, canReadTasks: boolean, canReadApprovals: boolean, signal?: AbortSignal) {
  const controller = new AbortController();
  const linked = signal ? AbortSignal.any([signal, controller.signal]) : controller.signal;
  try {
    const [recent, completed, failed, running, approvals] = await Promise.all([
      canReadTasks ? listTasks(projectId, { ...window, limit: 8 }, linked) : null,
      canReadTasks ? listTasks(projectId, { ...window, limit: 1, lifecycle: "completed" }, linked) : null,
      canReadTasks ? listTasks(projectId, { ...window, limit: 1, lifecycle: "failed" }, linked) : null,
      canReadTasks ? listTasks(projectId, { ...window, limit: 1, lifecycle: "running" }, linked) : null,
      canReadApprovals ? listApprovals(projectId, { limit: 1, execution_state: "pending" }, linked) : null,
    ]);
    linked.throwIfAborted();
    return {
      tasks: recent && completed && failed && running ? { total: recent.total, completed: completed.total, failed: failed.total, running: running.total } : null,
      recent: recent?.items ?? [], pendingApprovals: approvals?.total ?? null,
      fetchedAt: Date.now(),
    };
  } catch (error) { controller.abort(); throw error; }
}
