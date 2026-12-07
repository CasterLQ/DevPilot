import { afterEach, expect, it, vi } from "vitest";
import { listTasks } from "@/services/tasks";
import { controlLifecycles } from "@/types/control-task";

afterEach(() => vi.unstubAllGlobals());

const controlItem = (fields: Record<string, unknown> = {}) => ({
  task_id: "task-1",
  execution_id: "exec-1",
  session_id: "session-1",
  goal: "真实任务摘要",
  lifecycle: "SUCCEEDED",
  outcome: "completed",
  task_completed: true,
  attempt_no: 1,
  generation: 1,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:01:00Z",
  ...fields,
});

it("serializes project, lifecycle, session_id and pagination for /api/v1/tasks", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({
    items: [controlItem()],
    total: 25,
    limit: 20,
    offset: 20,
  })));
  vi.stubGlobal("fetch", fetcher);
  const signal = new AbortController().signal;
  const result = await listTasks("project-1", {
    lifecycle: "SUCCEEDED",
    session_id: "session-1",
    limit: 20,
    offset: 20,
  }, signal);
  const [url, init] = fetcher.mock.calls[0];
  const query = new URL(url, "http://app.test").searchParams;
  expect(url).toContain("/api/proxy/v1/tasks?");
  expect(Object.fromEntries(query)).toEqual({
    project_id: "project-1",
    lifecycle: "SUCCEEDED",
    session_id: "session-1",
    limit: "20",
    offset: "20",
  });
  expect(init.signal).toBe(signal);
  expect(result).toMatchObject({
    total: 25,
    offset: 20,
    items: [{
      task_id: "task-1",
      run_id: "exec-1",
      session_id: "session-1",
      project_id: "project-1",
      lifecycle: "SUCCEEDED",
      status: "SUCCEEDED",
      summary: "真实任务摘要",
    }],
  });
});

it.each(controlLifecycles)("passes control lifecycle %s in uppercase", async (lifecycle) => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })));
  vi.stubGlobal("fetch", fetcher);
  await listTasks("project-1", { lifecycle });
  expect(new URL(fetcher.mock.calls[0][0], "http://app.test").searchParams.get("lifecycle")).toBe(lifecycle);
});

it.each(["pagination", "item"])("rejects an invalid %s in control task pages", async (field) => {
  const page = {
    items: [controlItem(field === "item" ? { lifecycle: "UNKNOWN_STATE" } : {})],
    total: 1,
    limit: field === "pagination" ? 0 : 20,
    offset: 0,
  };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(page))));
  await expect(listTasks("project-1", {})).rejects.toBeInstanceOf(Error);
});

it("surfaces a query conflict without automatically retrying", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response("{}", { status: 409 }));
  vi.stubGlobal("fetch", fetcher);
  await expect(listTasks("project-1", {})).rejects.toMatchObject({ status: 409 });
  expect(fetcher).toHaveBeenCalledTimes(1);
});
