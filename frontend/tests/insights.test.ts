import { afterEach, expect, it, vi } from "vitest";
import { summarizeTrace } from "@/services/trace-summary";
import { getDashboard } from "@/services/dashboard";
import type { TaskEvent } from "@/types/api";

afterEach(() => vi.unstubAllGlobals());
const event = (fields: Partial<TaskEvent>): TaskEvent => ({ event_id: "e1", task_id: "t1", run_id: "r1", timestamp: "2026-11-06T00:00:00Z", event_type: "model_completed", stage: "Developer", ...fields });
it("deduplicates terminal events and preserves missing usage without adding parallel durations", () => {
  const first = event({ duration_ms: 500, usage: { total_tokens: 12 } });
  const summary = summarizeTrace([first, first, event({ event_id: "e2", stage: "Research", duration_ms: 700, usage: {}, estimated_tokens: 900 }), event({ event_id: "e3", event_type: "tool_started" }), event({ event_id: "e4", event_type: "tool_failed" })]);
  expect(summary).toMatchObject({ modelTerminals: 2, usageSamples: 1, reportedTokens: 12, toolsSucceeded: 0, toolsFailed: 1 });
  expect(summary.roles.map((role) => role.durationMs)).toEqual([500, 700]);
  expect(summarizeTrace([event({ usage: {}, estimated_tokens: 900 })]).reportedTokens).toBeNull();
  expect(summarizeTrace([]).reportedTokens).toBeNull();
});
it("uses authorized totals and the same time window, keeping approval counts independent", async () => {
  const fetcher = vi.fn().mockImplementation(async (url) => {
    const params = new URL(url, "http://app.test").searchParams;
    return new Response(JSON.stringify(String(url).includes("/approvals?") ? { approvals: [], total: 3, limit: 1, offset: 0 } : { items: [], total: params.has("lifecycle") ? 2 : 9, limit: Number(params.get("limit")), offset: 0 }));
  });
  vi.stubGlobal("fetch", fetcher);
  expect(await getDashboard("p1", { started_from: 0, started_before: 100 }, true, true)).toMatchObject({ tasks: { total: 9, completed: 2, failed: 2, running: 2 }, pendingApprovals: 3 });
  expect(fetcher).toHaveBeenCalledTimes(5);
  for (const [url] of fetcher.mock.calls) {
    const params = new URL(url, "http://app.test").searchParams;
    expect(params.get("project_id")).toBe("p1");
    expect(params.get("started_before")).toBe(String(url).includes("/approvals?") ? null : "100");
  }
  fetcher.mockClear();
  expect(await getDashboard("p1", {}, false, true)).toMatchObject({ tasks: null, recent: [], pendingApprovals: 3 });
  expect(fetcher).toHaveBeenCalledTimes(1);
});
