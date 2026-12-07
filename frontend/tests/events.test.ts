import { describe, expect, it } from "vitest";

import { decodeSseChunk, mapTaskEvent, mergeTaskEvents, parseSseFrame } from "@/services/events";

describe("business SSE adapter", () => {
  it("parses split frames and multiline data without consuming the next frame", () => {
    const first = decodeSseChunk("id: event-1\nevent: model_started\ndata: {\"x\":\ndata: 1}\n\npartial");
    expect(first.frames).toEqual([{ id: "event-1", event: "model_started", data: "{\"x\":\n1}" }]);
    expect(first.remainder).toBe("partial");
  });

  it("maps epoch seconds and keeps unknown events displayable", () => {
    const event = mapTaskEvent(parseSseFrame('id: e1\nevent: future_stage\ndata: {"task_id":"t1","timestamp":2,"status":"running"}')!);
    expect(event).toMatchObject({ event_id: "e1", task_id: "t1", event_type: "future_stage", timestamp: "1970-01-01T00:00:02.000Z" });
  });

  it("preserves P2 event fields needed by the trace inspector", () => {
    const event = mapTaskEvent(parseSseFrame('id: e2\nevent: tool_completed\ndata: {"event_id":"e2","task_id":"t1","timestamp":3,"event_type":"tool_completed","sequence":7,"workflow_id":"devpilot-analysis","attempt_no":2,"estimated_tokens":13,"usage":{"input_tokens":12},"source_refs":["kb:1"],"actor":{"kind":"agent","id":"reviewer"},"result":{"ok":true}}')!);
    expect(event).toMatchObject({
      sequence: 7,
      attempt: 2,
      attempt_no: 2,
      estimated_tokens: 13,
      workflow_id: "devpilot-analysis",
      usage: { input_tokens: 12 },
      source_refs: ["kb:1"],
      actor: { kind: "agent", id: "reviewer" },
      result: { ok: true },
    });
  });

  it("returns no mapped event for malformed frames", () => {
    expect(mapTaskEvent({ id: "", event: "x", data: "not-json" })).toBeNull();
  });

  it("deduplicates and sorts merged events by sequence while preserving unknown events", () => {
    const base = (id: string, sequence: number, event_type = "execution.stage_changed.v1") => ({
      event_id: id, sequence, task_id: "t1", run_id: "r1", timestamp: "2026-11-16T00:00:02.000Z", event_type,
    });
    expect(
      mergeTaskEvents([base("e2", 2)], [base("e1", 1), base("e2", 2), base("e3", 3, "future_event")]).map((e) => e.event_id),
    ).toEqual(["e1", "e2", "e3"]);
  });
});
