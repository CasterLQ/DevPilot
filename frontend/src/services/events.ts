import type { TaskEvent } from "@/types/api";
import { TaskEventSchema } from "@/types/schemas";
import { ControlTaskEventSchema } from "@/types/control-task";

export type SseFrame = { id: string; event: string; data: string };

export function mergeTaskEvents(current: TaskEvent[], incoming: TaskEvent[]) {
  const merged = new Map(current.map((event) => [event.event_id, event]));
  for (const event of incoming) merged.set(event.event_id, event);
  return [...merged.values()].sort((a, b) => (a.sequence ?? Number.MAX_SAFE_INTEGER) - (b.sequence ?? Number.MAX_SAFE_INTEGER));
}

export function assembleStreamedOutput(events: TaskEvent[]): string {
  const deltas = events
    .filter((event) => event.event_type === "output_delta" && typeof event.delta === "string" && event.delta.length > 0)
    .sort((a, b) => {
      const seqDiff = (a.sequence ?? Number.MAX_SAFE_INTEGER) - (b.sequence ?? Number.MAX_SAFE_INTEGER);
      if (seqDiff !== 0) return seqDiff;
      return (a.chunk_index ?? 0) - (b.chunk_index ?? 0);
    });
  return deltas.map((event) => event.delta ?? "").join("");
}

export function parseSseFrame(frame: string): SseFrame | null {
  let id = "";
  let event = "message";
  const data: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const separator = line.indexOf(":");
    const field = separator < 0 ? line : line.slice(0, separator);
    const value = separator < 0 ? "" : line.slice(separator + 1).replace(/^ /, "");
    if (field === "id") id = value;
    if (field === "event") event = value;
    if (field === "data") data.push(value);
  }
  return data.length ? { id, event, data: data.join("\n") } : null;
}

export function mapTaskEvent(frame: SseFrame): TaskEvent | null {
  try {
    const parsed = JSON.parse(frame.data) as Record<string, unknown>;
    if (frame.event === "task.event") {
      const { event_id, task_id, task_sequence, event } = ControlTaskEventSchema.parse(parsed);
      if (event_id !== frame.id || task_id !== event.task_id) return null;
      const payload = event.payload;
      const kind = event.message_type.replace(/^execution\./, "").replace(/\.v1$/, "");
      const eventType = kind === "stage_changed" ? `agent_${payload.status === "completed" ? "completed" : payload.status === "failed" ? "failed" : "started"}`
        : kind === "context_prepared" ? "context_prepared" : kind;
      return {
        event_id, task_id, run_id: event.execution_id, timestamp: event.occurred_at,
        event_type: eventType, sequence: task_sequence, execution_sequence: event.sequence,
        attempt_no: event.attempt_no, generation: event.generation,
        tenant_id: event.tenant_id, project_id: event.project_id, message_type: event.message_type,
        stage: typeof payload.stage === "string" ? payload.stage : undefined,
        status: typeof payload.status === "string" ? payload.status : kind === "tool_completed" ? "succeeded" : kind === "output_delta" ? (payload.is_final ? "completed" : "running") : undefined,
        duration_ms: typeof payload.duration_ms === "number" ? payload.duration_ms : undefined,
        delta: kind === "output_delta" && typeof payload.delta === "string" ? payload.delta : undefined,
        chunk_index: kind === "output_delta" && typeof payload.chunk_index === "number" ? payload.chunk_index : undefined,
        is_final: kind === "output_delta" && typeof payload.is_final === "boolean" ? payload.is_final : undefined,
        source_refs: Array.isArray(payload.source_refs) ? payload.source_refs : undefined,
        usage: kind === "usage_reported" ? payload : null,
        summary: payload,
      };
    }
    const checked = TaskEventSchema.safeParse({
      ...parsed,
      event_id: typeof parsed.event_id === "string" ? parsed.event_id : frame.id,
      run_id: typeof parsed.run_id === "string" ? parsed.run_id : String(parsed.task_id ?? ""),
      event_type: typeof parsed.event_type === "string" ? parsed.event_type : frame.event,
    });
    if (!checked.success) return null;
    const raw = checked.data as Record<string, unknown>;
    const eventId = typeof raw.event_id === "string" ? raw.event_id : frame.id;
    const taskId = typeof raw.task_id === "string" ? raw.task_id : "";
    if (!eventId || !taskId) return null;
    const timestamp = typeof raw.timestamp === "number"
      ? new Date(raw.timestamp * 1000).toISOString()
      : typeof raw.timestamp === "string" ? raw.timestamp : "";
    if (!timestamp || Number.isNaN(Date.parse(timestamp))) return null;
    const summary = typeof raw.summary === "object" && raw.summary !== null
      ? raw.summary as Record<string, unknown>
      : undefined;
    const actor = typeof raw.actor === "object" && raw.actor !== null
      ? raw.actor as Record<string, unknown>
      : summary && (summary.actor_type !== undefined || summary.actor_id !== undefined)
        ? { type: summary.actor_type, id: summary.actor_id }
        : null;
    return {
      ...raw,
      event_id: eventId,
      task_id: taskId,
      run_id: typeof raw.run_id === "string" ? raw.run_id : taskId,
      timestamp,
      event_type: typeof raw.event_type === "string" ? raw.event_type : frame.event,
      stage: typeof raw.stage === "string" ? raw.stage : undefined,
      status: typeof raw.status === "string" ? raw.status : undefined,
      duration_ms: typeof raw.duration_ms === "number" ? raw.duration_ms : undefined,
      sequence: typeof raw.sequence === "number" ? raw.sequence : undefined,
      attempt: typeof raw.attempt === "number" ? raw.attempt : typeof raw.attempt_no === "number" ? raw.attempt_no : undefined,
      attempt_no: typeof raw.attempt_no === "number" ? raw.attempt_no : undefined,
      workflow_id: typeof raw.workflow_id === "string" ? raw.workflow_id : undefined,
      estimated_tokens: typeof raw.estimated_tokens === "number" ? raw.estimated_tokens : undefined,
      usage: typeof raw.usage === "object" && raw.usage !== null ? raw.usage as Record<string, unknown> : null,
      source_refs: Array.isArray(raw.source_refs) ? raw.source_refs : undefined,
      actor,
      result: raw.result,
      summary,
    };
  } catch {
    return null;
  }
}

export function decodeSseChunk(buffer: string, final = false) {
  const parts = buffer.split(/\r?\n\r?\n/);
  const remainder = final ? "" : parts.pop() ?? "";
  const frames = parts.flatMap((part) => {
    const frame = parseSseFrame(part);
    return frame ? [frame] : [];
  });
  if (final && remainder.trim()) {
    const frame = parseSseFrame(remainder);
    if (frame) frames.push(frame);
  }
  return { frames, remainder };
}
