import { afterEach, describe, expect, it, vi } from "vitest";

import { cancelTask, getTask, reconcileTask, resumeGovernedTask, resumeTaskEvents } from "@/services/tasks";
import { actionPreview, governedTask } from "./fixtures/governance";

afterEach(() => vi.unstubAllGlobals());

describe("task event recovery", () => {
  it("continues after the last event, deduplicates by event ID and reads final task state", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response([
        "id: event-2",
        "event: agent_completed",
        'data: {"event_id":"event-2","task_id":"task-1","run_id":"run-1","timestamp":2,"event_type":"agent_completed","status":"succeeded"}',
        "",
        "",
      ].join("\n"), { headers: { "Content-Type": "text/event-stream" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        task_id: "task-1",
        run_id: "run-1",
        session_id: "session-1",
        project_id: "project-1",
        status: "COMPLETED",
        outcome: "success",
        task_completed: true,
        content: null,
        events: [{ event_id: "event-2", task_id: "task-1", run_id: "run-1", timestamp: 2, event_type: "agent_completed" }],
      }), { headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);

    const events = [{ event_id: "event-1", task_id: "task-1", run_id: "run-1", timestamp: "1970-01-01T00:00:01.000Z", event_type: "task_started" }];
    const seen = new Set(["event-1"]);
    const result = await resumeTaskEvents("task-1", "project-1", "event-1", new AbortController().signal, (event) => events.push(event), seen);

    expect(fetchMock.mock.calls[0][0]).toContain("/tasks/task-1/events?");
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("Last-Event-ID")).toBe("event-1");
    expect(events.map((event) => event.event_id)).toEqual(["event-1", "event-2"]);
    expect(result.status).toBe("COMPLETED");
    expect(result.events[0]?.timestamp).toBe("1970-01-01T00:00:02.000Z");
  });
});

describe("governance task responses", () => {
  it("parses the cancel envelope instead of treating it as a task", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      cancel_result: "cancel_requested",
      task: { task_id: "task-1", run_id: "run-1", session_id: "session-1", project_id: "project-1", status: "RUNNING", outcome: null, task_completed: false, content: null, events: [{ event_id: "event-1", task_id: "task-1", run_id: "run-1", timestamp: 2, event_type: "task_cancel_requested" }], lifecycle: "cancel_requested", native_status: "PAUSED", operation_state: "dispatching", late_cancel: false },
    }), { headers: { "Content-Type": "application/json" } })));
    await expect(cancelTask("task-1", "project-1")).resolves.toMatchObject({
      cancel_result: "cancel_requested",
      task: { lifecycle: "cancel_requested", operation_state: "dispatching", events: [{ timestamp: "1970-01-01T00:00:02.000Z" }] },
    });
  });

  it("accepts either the requester's task view or the approver's constrained preview on reconcile", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({
      ...actionPreview({ kind: "approval_preview", operation_state: "unknown" }),
    }), { headers: { "Content-Type": "application/json" } })));
    await expect(reconcileTask("task-1", "project-1")).resolves.toMatchObject({
      kind: "approval_preview", preview: { operation_state: "unknown" },
    });
  });
});

describe("governance operation boundaries", () => {
  it("resumes once with an empty body and preserves a business failure delivered over HTTP 200", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify(governedTask())));
    vi.stubGlobal("fetch", fetcher);
    const signal = new AbortController().signal;
    await expect(resumeGovernedTask("task-1", "project-1", signal)).resolves.toMatchObject({ outcome: "failed", reason_code: "approval_rejected" });
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toContain("/tasks/task-1/resume");
    expect(init.method).toBe("POST");
    expect(init.body).toBeUndefined();
    expect(init.signal).toBe(signal);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it.each(["get", "cancel", "resume", "reconcile"])("rejects mismatched task identity from %s", async (operation) => {
    const task = governedTask({ task_id: "other" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(operation === "cancel" ? { cancel_result: "cancelled", task } : task))));
    const requests = { get: getTask, cancel: cancelTask, resume: resumeGovernedTask, reconcile: reconcileTask };
    await expect(requests[operation as keyof typeof requests]("task-1", "project-1")).rejects.toMatchObject({ status: 409 });
  });

  it("rejects a reconcile preview bound to a different task", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(actionPreview({ task_id: "other" })))));
    await expect(reconcileTask("task-1", "project-1")).rejects.toMatchObject({ status: 409 });
  });

  it("passes cancel/reconcile abort signals and preserves late cancellation success", async () => {
    const signal = new AbortController().signal;
    const fetcher = vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("/cancel")
      ? { cancel_result: "late_cancel", task: governedTask({ task_completed: true, lifecycle: "completed", outcome: "completed", operation_state: "succeeded", late_cancel: true, issue_number: 7 }) }
      : actionPreview({ operation_state: "unknown" }))));
    vi.stubGlobal("fetch", fetcher);
    await expect(cancelTask("task-1", "project-1", signal)).resolves.toMatchObject({ task: { late_cancel: true, issue_number: 7, outcome: "completed" } });
    await expect(reconcileTask("task-1", "project-1", undefined, signal)).resolves.toMatchObject({ kind: "approval_preview", preview: { operation_state: "unknown" } });
    expect(fetcher.mock.calls.every(([, init]) => init.signal === signal)).toBe(true);
    expect(JSON.parse(fetcher.mock.calls[1][1].body)).toEqual({});
  });
});
