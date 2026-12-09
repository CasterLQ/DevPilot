import { expect, it } from "vitest";
import { summarizeTrace } from "@/services/trace-summary";
import { isAllowedBusinessRequest } from "@/lib/server/proxy-policy";
import { BasicInsightsSchema } from "@/features/insights/basic-insights";
import type { TaskEvent } from "@/types/api";

const event = (fields: Partial<TaskEvent>): TaskEvent => ({
  event_id: "e1",
  task_id: "t1",
  run_id: "r1",
  timestamp: "2026-11-16T00:00:00Z",
  event_type: "model_completed",
  stage: "Developer",
  ...fields,
});

it("deduplicates terminal events and preserves missing usage without adding parallel durations", () => {
  const first = event({ duration_ms: 500, usage: { total_tokens: 12 } });
  const summary = summarizeTrace([
    first,
    first,
    event({ event_id: "e2", stage: "Research", duration_ms: 700, usage: {}, estimated_tokens: 900 }),
    event({ event_id: "e3", event_type: "tool_started" }),
    event({ event_id: "e4", event_type: "tool_failed" }),
  ]);
  expect(summary).toMatchObject({ modelTerminals: 2, usageSamples: 1, reportedTokens: 12, toolsSucceeded: 0, toolsFailed: 1 });
  expect(summary.roles.map((role) => role.durationMs)).toEqual([500, 700]);
  expect(summarizeTrace([event({ usage: {}, estimated_tokens: 900 })]).reportedTokens).toBeNull();
  expect(summarizeTrace([]).reportedTokens).toBeNull();
});

it("allows only exact GET v1/insights through the BFF proxy policy", () => {
  expect(isAllowedBusinessRequest("GET", ["v1", "insights"])).toBe(true);
  expect(isAllowedBusinessRequest("POST", ["v1", "insights"])).toBe(false);
  expect(isAllowedBusinessRequest("GET", ["v1", "insights", "other"])).toBe(false);
  expect(isAllowedBusinessRequest("GET", ["devpilot", "dashboard"])).toBe(false);
  expect(isAllowedBusinessRequest("GET", ["devpilot", "observability", "summary"])).toBe(false);
});

it("validates v1 basic insights payload while preserving null unavailable token usage", () => {
  const parsed = BasicInsightsSchema.parse({
    totals: { tasks: 12, completed: 8, failed: 2 },
    duration_basis: "task_wall_time_including_queue",
    duration: { measured_tasks: 10, average_task_wall_ms: 4250.5 },
    usage: {
      reported_requests: 0,
      missing_requests: 5,
      input_tokens: null,
      output_tokens: null,
      status: "unavailable",
    },
  });
  expect(parsed.totals.completed).toBe(8);
  expect(parsed.usage.input_tokens).toBeNull();
  expect(parsed.usage.output_tokens).toBeNull();
});
