import { expect, it } from "vitest";
import { approvalCapabilities, taskCapabilities, shouldPollApproval } from "@/services/governance-state";
import { actionPreview, governedTask } from "./fixtures/governance";
import { ActionPreviewSchema } from "@/types/schemas";

const preview = (fields = {}) => ActionPreviewSchema.parse(actionPreview(fields));
it("offers decisions to another approver and revocation to owner or approver", () => {
  expect(approvalCapabilities(preview(), "reviewer", ["approver"])).toMatchObject({ decide: true, revoke: true });
  expect(approvalCapabilities(preview(), "alice", ["developer", "approver"])).toMatchObject({ decide: false, revoke: true });
  expect(approvalCapabilities(preview(), "viewer", ["viewer"])).toMatchObject({ decide: false, revoke: false });
});
it.each(["unknown", "dispatching"])("restricts %s to reconciliation", (operation) => {
  const current = preview({ execution_state: "consumed", operation_state: operation });
  expect(approvalCapabilities(current, "reviewer", ["approver"])).toEqual({ decide: false, revoke: false, reconcile: true });
  expect(taskCapabilities(governedTask({ is_terminal: false, lifecycle: "reconciliation_required", outcome: null, operation_state: operation }), current, "alice", true)).toEqual({ resume: false, cancel: false, reconcile: true });
});
it("requires matching owner/task scope and a known approved prepared state before resume", () => {
  const current = preview({ execution_state: "ready", approval_status: "approved" });
  const task = governedTask({ is_terminal: false, lifecycle: "waiting_approval", outcome: null, operation_state: "prepared" });
  expect(taskCapabilities(task, current, "alice", true).resume).toBe(true);
  for (const changed of [preview({ execution_state: "pending" }), preview({ ...current, operation_state: "future" }), preview({ ...current, task_id: "other" }), preview({ ...current, expires_at: 1 })]) {
    expect(taskCapabilities(task, changed, "alice", true).resume).toBe(false);
  }
  expect(taskCapabilities(task, current, "bob", true).resume).toBe(false);
});
it("stops polling authoritative terminal snapshots and preserves unknown states safely", () => {
  expect(shouldPollApproval(preview())).toBe(true);
  expect(shouldPollApproval(preview({ operation_state: "succeeded", task_completed: true, is_terminal: true, outcome: "completed" }))).toBe(false);
  expect(approvalCapabilities(preview({ execution_state: "future" }), "reviewer", ["approver"])).toEqual({ decide: false, revoke: false, reconcile: false });
});
