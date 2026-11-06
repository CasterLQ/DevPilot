import { afterEach, expect, it, vi } from "vitest";
import { listTasks } from "@/services/tasks";

afterEach(() => vi.unstubAllGlobals());
const summary = { task_id: "task-1", run_id: "run-1", session_id: "session-1", project_id: "project-1", workflow_id: "devpilot-analysis", status: "PAUSED", lifecycle: "completed", started_at: 100, summary: "真实任务摘要" };

it("preserves literal search and half-open times when serializing combined task filters", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [summary], total: 25, limit: 20, offset: 20 })));
  vi.stubGlobal("fetch", fetcher);
  const signal = new AbortController().signal;
  const result = await listTasks("project-1", { q: "%_ +中文".padEnd(200, "x"), lifecycle: "completed", workflow_id: "devpilot-analysis", started_from: 0, started_before: 100.5, limit: 20, offset: 20 }, signal);
  const [url, init] = fetcher.mock.calls[0];
  const query = new URL(url, "http://app.test").searchParams;
  expect(Object.fromEntries(query)).toEqual({ project_id: "project-1", q: "%_ +中文".padEnd(200, "x"), lifecycle: "completed", workflow_id: "devpilot-analysis", started_from: "0", started_before: "100.5", limit: "20", offset: "20" });
  expect(init.signal).toBe(signal);
  expect(result).toMatchObject({ total: 25, offset: 20, items: [{ session_id: "session-1", lifecycle: "completed", status: "PAUSED" }] });
  expect(result.items[0]).not.toHaveProperty("task_completed");
});

it.each(["pending", "running", "completed", "failed", "cancelled", "paused", "waiting_approval", "recovering", "cancel_requested", "reconciliation_required"] as const)("passes lifecycle %s unchanged", async (lifecycle) => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })));
  vi.stubGlobal("fetch", fetcher);
  await listTasks("project-1", { lifecycle });
  expect(new URL(fetcher.mock.calls[0][0], "http://app.test").searchParams.get("lifecycle")).toBe(lifecycle);
});

it.each(["project", "pagination", "summary"])("rejects an invalid %s in task pages", async (field) => {
  const page = { items: [{ ...summary, ...(field === "project" ? { project_id: "other" } : field === "summary" ? { started_at: "bad" } : {}) }], total: 1, limit: field === "pagination" ? 0 : 20, offset: 0 };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(page))));
  await expect(listTasks("project-1", {})).rejects.toBeInstanceOf(Error);
});

it("retains future lifecycle strings for safe display", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [{ ...summary, lifecycle: "future" }], total: 1, limit: 20, offset: 0 }))));
  await expect(listTasks("project-1", {})).resolves.toMatchObject({ items: [{ lifecycle: "future" }] });
});

it("surfaces a query projection conflict for caller-controlled refresh", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response("{}", { status: 409 }));
  vi.stubGlobal("fetch", fetcher);
  await expect(listTasks("project-1", {})).rejects.toMatchObject({ status: 409 });
  expect(fetcher).toHaveBeenCalledTimes(1);
});
