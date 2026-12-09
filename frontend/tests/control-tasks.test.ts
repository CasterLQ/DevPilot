import { afterEach, expect, it, vi } from "vitest";
import { apiFetch } from "@/services/api-client";
import { followTaskEvents, streamTask, getTask, cancelTask } from "@/services/tasks";
import { mapTaskEvent } from "@/services/events";
import { getTaskPresentation } from "@/services/task-state";

vi.mock("@/services/api-client", () => ({ apiFetch: vi.fn(), apiJson: vi.fn() }));
afterEach(() => { vi.resetAllMocks(); vi.useRealTimers(); });
const task = (lifecycle = "RUNNING") => ({ task_id: "t1", execution_id: "x1", project_id: "p1", session_id: "s1", attempt_no: 1, generation: 1, lifecycle, outcome: lifecycle === "SUCCEEDED" ? "completed" : null, task_completed: lifecycle === "SUCCEEDED", event_coverage: "complete", report_ref: null });
function wire(id: string, sequence: number, type = "execution.stage_changed.v1", payload: Record<string, unknown> = { stage: "Planner", status: "running" }) {
  return { event_id: id, task_id: "t1", task_sequence: sequence, event: { schema_version: "1.0", message_type: type, occurred_at: "2026-11-16T00:00:00Z", tenant_id: "tenant", project_id: "p1", task_id: "t1", execution_id: "x1", attempt_no: 1, generation: 1, sequence, payload } };
}
const sse = (events: ReturnType<typeof wire>[]) => new Response(events.map((event) => `id: ${event.event_id}\nevent: task.event\ndata: ${JSON.stringify(event)}\n\n`).join(""), { headers: { "Content-Type": "text/event-stream" } });

it("preserves native usage, source and ordering fields and separates business success", () => {
  const event = wire("e1", 3, "execution.usage_reported.v1", { stage: "Planner", usage_status: "unavailable", input_tokens: null, output_tokens: null });
  const mapped = mapTaskEvent({ id: "e1", event: "task.event", data: JSON.stringify(event) });
  expect(mapped).toMatchObject({ sequence: 3, attempt_no: 1, generation: 1, usage: { input_tokens: null, usage_status: "unavailable" } });
  const display = { ...task("SUCCEEDED"), run_id: "x1", status: "SUCCEEDED", content: null, events: [], outcome: "insufficient_evidence", task_completed: false };
  expect(getTaskPresentation(display)).toMatchObject({ label: "证据不足", isBusinessSuccess: false });
});

it("continues beyond five normal SSE closures and resumes after the last unique event", async () => {
  let reads = 0;
  let streams = 0;
  vi.mocked(apiFetch).mockImplementation(async (input) => {
    if (String(input).endsWith("/stream")) {
      streams++;
      if (streams === 1) return sse([wire("e1", 1)]);
      if (streams === 2) return sse([wire("e1", 1), wire("e2", 2)]);
      if (streams === 7) return sse([wire("e3", 3, "execution.finished.v1", {})]);
      return sse([]);
    }
    return Response.json(task(++reads >= 14 ? "SUCCEEDED" : "RUNNING"));
  });
  const events: string[] = [];
  const result = await followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: (event) => events.push(event.event_id) });
  expect(result.lifecycle).toBe("SUCCEEDED");
  expect(streams).toBe(7);
  expect(events).toEqual(["e1", "e2", "e3"]);
  const calls = vi.mocked(apiFetch).mock.calls.filter(([url]) => String(url).endsWith("/stream"));
  expect(new Headers(calls[1][1]?.headers).get("Last-Event-ID")).toBe("e1");
  expect(new Headers(calls[6][1]?.headers).get("Last-Event-ID")).toBe("e2");
}, 10_000);

it("submits JSON with a stable idempotency key and does not automatically repeat an uncertain POST", async () => {
  vi.mocked(apiFetch).mockRejectedValue(new TypeError("connection lost"));
  await expect(streamTask({ project_id: "p1", message: "goal", session_id: "s1", idempotencyKey: "intent-1", stream: true }, new AbortController().signal, vi.fn())).rejects.toThrow("connection lost");
  expect(apiFetch).toHaveBeenCalledTimes(1);
  const [url, init] = vi.mocked(apiFetch).mock.calls[0];
  expect(url).toBe("/api/proxy/v1/tasks");
  expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("intent-1");
  expect(JSON.parse(String(init?.body))).toEqual({ project_id: "p1", message: "goal", session_id: "s1" });
});

it("reads a separately published report and accepts the native analysis cancellation DTO", async () => {
  vi.mocked(apiFetch)
    .mockResolvedValueOnce(Response.json({ ...task("SUCCEEDED"), report_ref: { artifact_id: "a1" } }))
    .mockResolvedValueOnce(Response.json({ task_id: "t1", project_id: "p1", execution_id: "x1", markdown: "actual report" }))
    .mockResolvedValueOnce(Response.json(task("CANCEL_REQUESTED")));
  expect((await getTask("t1", "p1")).content?.markdown).toBe("actual report");
  expect((await cancelTask("t1", "p1")).task.lifecycle).toBe("CANCEL_REQUESTED");
});

it("stops a denied stream without reconnecting", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(Response.json(task())).mockResolvedValueOnce(Response.json({ code: "FORBIDDEN" }, { status: 403 }));
  await expect(followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() })).rejects.toMatchObject({ status: 403 });
  expect(apiFetch).toHaveBeenCalledTimes(2);
});

it("recovers a lost initial status GET without repeating the task creation", async () => {
  vi.useFakeTimers();
  vi.mocked(apiFetch).mockRejectedValueOnce(new TypeError("offline"))
    .mockResolvedValueOnce(Response.json(task("SUCCEEDED")))
    .mockResolvedValueOnce(sse([wire("end", 1, "execution.finished.v1", {})]))
    .mockResolvedValueOnce(Response.json(task("SUCCEEDED")));
  const result = followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() })
    .then((value) => value, (error) => error);
  await vi.runAllTimersAsync();
  expect(await result).toMatchObject({ lifecycle: "SUCCEEDED" });
  expect(vi.mocked(apiFetch).mock.calls.every(([, init]) => !init?.method || init.method === "GET")).toBe(true);
});

it("waits for Retry-After when the backend throttles an event subscription", async () => {
  vi.useFakeTimers();
  vi.mocked(apiFetch).mockResolvedValueOnce(Response.json(task()))
    .mockResolvedValueOnce(Response.json({ code: "RATE_LIMITED" }, { status: 429, headers: { "Retry-After": "3" } }))
    .mockResolvedValueOnce(Response.json(task("SUCCEEDED")))
    .mockResolvedValueOnce(sse([wire("end", 1, "execution.finished.v1", {})]))
    .mockResolvedValueOnce(Response.json(task("SUCCEEDED")));
  const result = followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() })
    .then((value) => value, (error) => error);
  await vi.advanceTimersByTimeAsync(2999);
  expect(apiFetch).toHaveBeenCalledTimes(2);
  await vi.runAllTimersAsync();
  expect(await result).toMatchObject({ lifecycle: "SUCCEEDED" });
});

it("retries a temporary status 503 and stops immediately on denied recovery", async () => {
  vi.useFakeTimers();
  vi.mocked(apiFetch).mockResolvedValueOnce(Response.json({}, { status: 503 }))
    .mockResolvedValueOnce(Response.json({}, { status: 403 }));
  const result = followTaskEvents("t1", "p1", { signal: new AbortController().signal, onEvent: vi.fn() })
    .then((value) => value, (error) => error);
  await vi.runAllTimersAsync();
  expect(await result).toMatchObject({ status: 403 });
  expect(apiFetch).toHaveBeenCalledTimes(2);
});
