import { describe, expect, it } from "vitest";

import { getTaskPresentation } from "@/services/task-state";
import type { TaskView } from "@/types/api";

function task(fields: Partial<TaskView> = {}): TaskView {
  return {
    task_id: "task-1", run_id: "run-1", session_id: "session-1", project_id: "project-1",
    status: "COMPLETED", outcome: "completed", task_completed: true, content: null, events: [],
    lifecycle: "completed", native_status: "PAUSED", is_terminal: true,
    operation_state: "succeeded", late_cancel: false, ...fields,
  };
}

describe("P2 task state presentation", () => {
  it("does not call approval waits, recovery, or cancel requests successful", () => {
    for (const view of [
      task({ lifecycle: "waiting_approval", status: "PENDING", task_completed: false }),
      task({ lifecycle: "recovering", status: "RUNNING", task_completed: false }),
      task({ lifecycle: "cancel_requested", status: "RUNNING", task_completed: false }),
      task({ lifecycle: "reconciliation_required", operation_state: "unknown", status: "ERROR", task_completed: false }),
      task({ lifecycle: "completed", operation_state: "unknown", status: "COMPLETED", task_completed: true, outcome: "completed" }),
      task({ lifecycle: "completed", operation_state: "dispatching", status: "COMPLETED", task_completed: true, outcome: "completed" }),
      task({ lifecycle: "future_state", status: "FUTURE", task_completed: false }),
      task({ lifecycle: "future_state", status: "FUTURE", task_completed: true, outcome: "completed" }),
      task({ lifecycle: "paused", status: "PAUSED", task_completed: true, outcome: "completed" }),
      task({ lifecycle: "running", status: "RUNNING", task_completed: true, outcome: "completed" }),
    ]) {
      expect(getTaskPresentation(view).isBusinessSuccess).toBe(false);
    }
  });

  it("keeps ledger success when the native workflow remains paused and reports late cancel", () => {
    const view = task({ native_status: "PAUSED", late_cancel: true });
    expect(getTaskPresentation(view)).toMatchObject({
      label: "已完成",
      isBusinessSuccess: true,
      lateCancel: true,
    });
  });

  it("labels an in-flight external operation without implying successful completion", () => {
    expect(getTaskPresentation(task({ operation_state: "dispatching", task_completed: false }))).toMatchObject({
      label: "外部操作执行中", isBusinessSuccess: false,
    });
  });
});
