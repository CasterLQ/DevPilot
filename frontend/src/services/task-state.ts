import type { TaskView } from "@/types/api";

const nonSuccessLifecycles = new Set([
  "waiting_approval", "paused", "recovering", "cancel_requested", "reconciliation_required",
]);
const knownLifecycles = new Set([
  "pending", "running", "waiting_approval", "paused", "recovering", "cancel_requested",
  "reconciliation_required", "completed", "failed", "cancelled",
]);

export function getTaskPresentation(task: TaskView) {
  const lifecycle = task.lifecycle?.toLowerCase() ?? "";
  const successful = task.task_completed === true
    && (!lifecycle || lifecycle === "completed")
    && (!task.operation_state || task.operation_state === "succeeded")
    && task.outcome !== "failed"
    && task.outcome !== "cancelled"
    && !nonSuccessLifecycles.has(lifecycle);
  const label = successful ? "已完成"
    : lifecycle === "waiting_approval" ? "等待审批"
      : lifecycle === "recovering" ? "恢复执行中"
        : lifecycle === "cancel_requested" ? "正在取消"
          : lifecycle === "reconciliation_required" || task.operation_state === "unknown" ? "需要核对"
          : task.operation_state === "dispatching" ? "外部操作执行中"
            : task.operation_state === "failed" ? "外部操作失败"
            : lifecycle && !knownLifecycles.has(lifecycle) ? "未知状态"
              : task.outcome === "failed" || task.status === "ERROR" ? "执行失败"
                : task.outcome === "cancelled" ? "已取消"
                  : task.status === "RUNNING" ? "执行中" : task.status || "状态未知";
  return { label, isBusinessSuccess: successful, lateCancel: task.late_cancel === true };
}
