import { afterEach, expect, it, vi } from "vitest";
import { summarizeTrace } from "@/services/trace-summary";
import { getDashboard } from "@/services/dashboard";
import { getObservabilitySummary } from "@/services/insights";
import { dashboardFixture, summaryFixture, bucketFixture } from "./fixtures/insights";
import { isAllowedBusinessRequest } from "@/lib/server/proxy-policy";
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
it("reads a single authorized dashboard snapshot and preserves zero window boundaries", async () => {
  const fetcher = vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(dashboardFixture(url))));
  vi.stubGlobal("fetch", fetcher);
  expect(await getDashboard("p1", { started_from: 0, started_before: 100 })).toMatchObject({ task_counts: { total: 9 }, pending_approvals: { count: 3, time_basis: "current_all_time" } });
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(fetcher.mock.calls[0][0]).toBe("/api/proxy/devpilot/dashboard?project_id=p1&started_from=0&started_before=100");
});
it("allows only the two exact aggregate GET paths", () => {
  for (const path of ["devpilot/dashboard", "devpilot/observability/summary"]) {
    expect(isAllowedBusinessRequest("GET", path.split("/"))).toBe(true);
    expect(isAllowedBusinessRequest("POST", path.split("/"))).toBe(false);
    expect(isAllowedBusinessRequest("GET", `${path}/other`.split("/"))).toBe(false);
  }
});
it("preserves denied fields, reported zero, missing usage and clipped UTC buckets", async () => {
  const dashboard = { ...dashboardFixture(), task_counts: null, recent_tasks: null };
  const summary = summaryFixture();
  summary.trend.buckets = [bucketFixture(0, 3600), bucketFixture(3600, 3700)];
  summary.trend.buckets[1].usage = { ...summary.usage, reported_total_tokens: 0, sample_count: 1, eligible_count: 2 };
  const fetcher = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(dashboard))).mockResolvedValueOnce(new Response(JSON.stringify(summary)));
  vi.stubGlobal("fetch", fetcher);
  expect((await getDashboard("p1", {})).recent_tasks).toBeNull();
  const result = await getObservabilitySummary("p1", {});
  expect(result.usage.reported_total_tokens).toBeNull();
  expect(result.trend.buckets[1]).toMatchObject({ started_before: 3700, usage: { reported_total_tokens: 0, sample_count: 1 } });
});
it("re-reads one conflict but never retries authorization failures or repeated conflicts", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(new Response("{}", { status: 409 })).mockResolvedValueOnce(new Response(JSON.stringify(dashboardFixture())));
  vi.stubGlobal("fetch", fetcher);
  await getDashboard("p1", {});
  expect(fetcher).toHaveBeenCalledTimes(2);
  fetcher.mockReset().mockImplementation(async () => new Response("{}", { status: 403 }));
  await expect(getDashboard("p1", {})).rejects.toMatchObject({ status: 403 });
  expect(fetcher).toHaveBeenCalledTimes(1);
  fetcher.mockReset().mockImplementation(async () => new Response("{}", { status: 409 }));
  await expect(getDashboard("p1", {})).rejects.toMatchObject({ status: 409 });
  expect(fetcher).toHaveBeenCalledTimes(2);
});
it("rejects mismatched metadata and aborts late responses without exposing data", async () => {
  const bad = summaryFixture(); bad.workflow_id = "other";
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => new Response(JSON.stringify(bad))));
  await expect(getObservabilitySummary("p1", {})).rejects.toMatchObject({ status: 409 });
  const controller = new AbortController();
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => { controller.abort(); return new Response(JSON.stringify(dashboardFixture())); }));
  await expect(getDashboard("p1", {}, controller.signal)).rejects.toMatchObject({ name: "AbortError" });
});
