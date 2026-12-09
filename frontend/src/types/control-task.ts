import { z } from "zod";

export const controlLifecycles = ["QUEUED", "DISPATCHED", "RUNNING", "SUCCEEDED", "FAILED", "CANCEL_REQUESTED", "CANCELLED"] as const;
const lifecycle = z.enum(controlLifecycles);
const outcome = z.enum(["completed", "insufficient_evidence", "needs_clarification", "execution_error"]).nullable();
export const ControlTaskSchema = z.object({
  task_id: z.string().min(1), execution_id: z.string().min(1), project_id: z.string().min(1), session_id: z.string().min(1),
  attempt_no: z.number().int().positive(), generation: z.number().int().positive(), lifecycle, outcome, task_completed: z.boolean(),
  event_coverage: z.enum(["complete", "gap"]).optional(), report_ref: z.record(z.string(), z.unknown()).nullable().optional(),
});
export const ControlTaskPageSchema = z.object({
  items: z.array(z.object({
    task_id: z.string(), execution_id: z.string(), session_id: z.string(), goal: z.string(), lifecycle, outcome, task_completed: z.boolean(),
    attempt_no: z.number().int().positive(), generation: z.number().int().positive(), created_at: z.string(), updated_at: z.string(),
  })),
  total: z.number().int().nonnegative(), limit: z.number().int().min(1).max(100), offset: z.number().int().nonnegative(),
});
export const ControlTaskEventSchema = z.object({
  event_id: z.string().min(1), task_id: z.string().min(1), task_sequence: z.number().int().positive(),
  event: z.object({
    schema_version: z.literal("1.0"), message_type: z.string().min(1), occurred_at: z.string().datetime({ offset: true }),
    tenant_id: z.string(), project_id: z.string(), task_id: z.string(), execution_id: z.string(),
    attempt_no: z.number().int().positive(), generation: z.number().int().positive(), sequence: z.number().int().positive(),
    payload: z.record(z.string(), z.unknown()),
  }).passthrough(),
});
export type ControlTask = z.infer<typeof ControlTaskSchema>;
export const controlLifecycleLabels: Record<typeof controlLifecycles[number], string> = {
  QUEUED: "排队中", DISPATCHED: "已派发", RUNNING: "执行中", SUCCEEDED: "执行成功", FAILED: "执行失败", CANCEL_REQUESTED: "取消处理中", CANCELLED: "已取消",
};
