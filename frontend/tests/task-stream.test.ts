import { afterEach, expect, it, vi } from "vitest";
import { followTaskEvents, streamTask } from "@/services/tasks";
import { mergeTaskEvents } from "@/services/events";
import type { TaskEvent } from "@/types/api";

const event = (id: string, sequence: number) => ({ event_id: id, sequence, task_id: "t1", run_id: "r1", timestamp: "1970-01-01T00:00:02.000Z", event_type: "task_paused" });
const view = (lifecycle = "completed") => ({ task_id: "t1", run_id: "r1", session_id: "s1", project_id: "p1", status: lifecycle === "completed" ? "COMPLETED" : "RUNNING", lifecycle, task_completed: lifecycle === "completed", outcome: null, content: null, events: [], cursor: "e2", is_terminal: lifecycle === "completed" });
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
const sse = (events: TaskEvent[]) => new Response(events.map((e) => `id: ${e.event_id}\ndata: ${JSON.stringify(e)}\n\n`).join(""), { headers: { "Content-Type": "text/event-stream" } });
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

it("deduplicates and sorts events by sequence while preserving unknown events", () => {
  expect(mergeTaskEvents([event("e2", 2)], [event("e1", 1), event("e2", 2), { ...event("e3", 3), event_type: "future_event" }]).map((e) => e.event_id)).toEqual(["e1", "e2", "e3"]);
});

it("reads beyond a historical pause and GETs authoritative state after EOF", async () => {
  const received: TaskEvent[] = [];
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(sse([event("e1", 1), { ...event("e2", 2), event_type: "task_completed" }])).mockResolvedValueOnce(json(view())));
  const result = await followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: (e: TaskEvent) => received.push(e) });
  expect(received.map((e) => e.event_id)).toEqual(["e1", "e2"]);
  expect(result.lifecycle).toBe("completed");
});

it.each(["waiting_approval", "paused", "reconciliation_required", "cancel_requested"])("does not spin on normal %s EOF", async (lifecycle) => {
  const fetcher = vi.fn().mockResolvedValueOnce(sse([])).mockResolvedValueOnce(json(view(lifecycle)));
  vi.stubGlobal("fetch", fetcher);
  const result = await followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() });
  expect(result.lifecycle).toBe(lifecycle);
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("reconnects a running EOF using the server cursor without POSTing again", async () => {
  vi.useFakeTimers();
  const fetcher = vi.fn().mockResolvedValueOnce(sse([event("e1", 1)])).mockResolvedValueOnce(json(view("running"))).mockResolvedValueOnce(sse([event("e2", 2)])).mockResolvedValueOnce(json(view()));
  vi.stubGlobal("fetch", fetcher);
  const result = followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() });
  await vi.runAllTimersAsync();
  expect((await result).lifecycle).toBe("completed");
  expect(new Headers(fetcher.mock.calls[2][1].headers).get("Last-Event-ID")).toBe("e2");
  expect(fetcher.mock.calls.every(([, init]) => !init.method || init.method === "GET")).toBe(true);
});

it.each([400, 401, 403, 404])("stops immediately on permission/cursor status %i", async (status) => {
  const fetcher = vi.fn().mockResolvedValue(json({}, status));
  vi.stubGlobal("fetch", fetcher);
  await expect(followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() })).rejects.toMatchObject({ status });
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("uses at most five retries for network errors", async () => {
  vi.useFakeTimers();
  const fetcher = vi.fn().mockRejectedValue(new TypeError("offline"));
  vi.stubGlobal("fetch", fetcher);
  const result = followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() }).catch((error: Error) => error);
  await vi.runAllTimersAsync();
  expect(await result).toBeInstanceOf(Error);
  expect(fetcher).toHaveBeenCalledTimes(6);
});

it("does not retry after user abort during backoff", async () => {
  vi.useFakeTimers();
  const controller = new AbortController();
  const fetcher = vi.fn().mockRejectedValue(new TypeError("offline"));
  vi.stubGlobal("fetch", fetcher);
  const result = followTaskEvents("t1", "p1", { signal: controller.signal, onEvent: vi.fn() }).catch((error: Error) => error);
  await vi.advanceTimersByTimeAsync(100);
  controller.abort();
  await vi.runAllTimersAsync();
  expect((await result).name).toBe("AbortError");
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("never resubmits an initial POST whose response was lost", async () => {
  const fetcher = vi.fn().mockRejectedValue(new TypeError("connection reset"));
  vi.stubGlobal("fetch", fetcher);
  await expect(streamTask({ project_id: "p1", message: "hello", stream: true }, new AbortController().signal, vi.fn())).rejects.toThrow();
  expect(fetcher).toHaveBeenCalledTimes(1);
});

it("recovers a failed final task read through GET without repeating the creation POST", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(new Response("", { headers: { "Content-Type": "text/event-stream", "X-Task-ID": "t1" } })).mockRejectedValueOnce(new TypeError("offline at final GET")).mockResolvedValueOnce(sse([])).mockResolvedValueOnce(json(view()));
  vi.stubGlobal("fetch", fetcher);
  const result = await streamTask({ project_id: "p1", message: "hello", stream: true }, new AbortController().signal, vi.fn());
  expect(result.result?.task_id).toBe("t1");
  expect(fetcher.mock.calls.filter(([, init]) => init.method === "POST")).toHaveLength(1);
});

it("honors Retry-After before retrying a 429 event subscription", async () => {
  vi.useFakeTimers();
  const fetcher = vi.fn().mockResolvedValueOnce(new Response("{}", { status: 429, headers: { "Retry-After": "5" } })).mockResolvedValueOnce(sse([])).mockResolvedValueOnce(json(view()));
  vi.stubGlobal("fetch", fetcher);
  const result = followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() });
  await vi.advanceTimersByTimeAsync(4000);
  expect(fetcher).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1000);
  expect((await result).task_id).toBe("t1");
});
