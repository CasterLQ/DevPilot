import { z } from "zod";
import { TaskSummarySchema } from "./schemas";

const count = z.number().int().nonnegative();
const value = z.number().finite().nonnegative();
const windowSchema = z.object({ started_from: value.nullable(), started_before: value.nullable() });
const metadata = {
  project_id: z.string().min(1), generated_at: value,
  time_basis: z.literal("task_started_at"), window: windowSchema,
};
const terminal = z.object({ unit: z.literal("terminal_event"), total: count, completed: count, failed: count, unclassified: count });
const duration = z.object({
  unit: z.literal("ms"), measurement: z.string(),
  sum_ms: value.nullable(), mean_ms: value.nullable(), min_ms: value.nullable(), max_ms: value.nullable(),
  sample_count: count, eligible_count: count,
});
const metrics = {
  coverage: z.object({ task_count: count, attempt_count: count }),
  terminal_tools: terminal.extend({ attribution: z.object({ recorded_mcp: count, legacy_mcp: count, other: count }) }),
  role_executions: terminal,
  usage: z.object({ reported_total_tokens: count.nullable(), sample_count: count, eligible_count: count, coverage_unit: z.literal("role_terminal_event") }),
  durations: z.object({
    role_execution: duration.extend({ measurement: z.literal("agent_run_including_tools") }),
    tool_call: duration.extend({ measurement: z.literal("tool_invocation") }),
    task_wall_clock: duration.extend({ measurement: z.literal("logical_task_created_to_terminal_event") }),
    provider_request: z.null(),
  }),
};

export const DashboardSchema = z.object({
  ...metadata,
  task_counts: z.object({ total: count, by_lifecycle: z.record(z.string(), count) }).nullable(),
  recent_tasks: z.array(TaskSummarySchema).max(8).nullable(),
  pending_approvals: z.object({ count, state: z.literal("pending"), scope: z.enum(["own", "project"]), time_basis: z.literal("current_all_time") }).nullable(),
}).refine((data) => (data.task_counts === null) === (data.recent_tasks === null), "Inconsistent task access");

export const ObservabilitySummarySchema = z.object({
  ...metadata, ...metrics, workflow_id: z.string().nullable(),
  provider_request_count: z.null(), cost: z.null(),
  trend: z.object({
    time_basis: z.literal("task_started_at"), alignment: z.literal("unix_epoch_utc"), bucket_seconds: value.positive(),
    buckets: z.array(z.object({ ...metrics, started_from: value, started_before: value }).refine((data) => data.started_before > data.started_from)),
  }),
}).refine((data) => data.trend.buckets.every((bucket, index, items) => index === 0 || bucket.started_from >= items[index - 1].started_before), "Overlapping trend buckets");

export type DashboardSnapshot = z.infer<typeof DashboardSchema>;
export type ObservabilitySummary = z.infer<typeof ObservabilitySummarySchema>;
export type InsightMetrics = Pick<ObservabilitySummary, "coverage" | "terminal_tools" | "role_executions" | "usage" | "durations">;
export type InsightBucket = ObservabilitySummary["trend"]["buckets"][number];
export type InsightWindow = { started_from?: number; started_before?: number };
export type InsightFilters = InsightWindow & { workflow_id?: string };
