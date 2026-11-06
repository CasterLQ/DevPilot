import type { TaskEvent } from "@/types/api";
import { mergeTaskEvents } from "./events";

function nonnegative(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

export function summarizeTrace(events: TaskEvent[]) {
  const unique = mergeTaskEvents([], events);
  const models = unique.filter((event) => ["model_completed", "model_failed"].includes(event.event_type));
  const usage = models.map((event) => event.usage?.total_tokens).filter((value): value is number => nonnegative(value) && Number.isSafeInteger(value));
  const sum = usage.reduce((total, value) => total + value, 0);
  return {
    events: unique,
    modelTerminals: models.length,
    usageSamples: usage.length,
    reportedTokens: usage.length && Number.isSafeInteger(sum) ? sum : null,
    toolsSucceeded: unique.filter((event) => event.event_type === "tool_completed").length,
    toolsFailed: unique.filter((event) => event.event_type === "tool_failed").length,
    sourceRefs: [...new Set(unique.flatMap((event) => event.source_refs ?? []).filter((value): value is string => typeof value === "string"))],
    roles: models.map((event) => ({
      eventId: event.event_id, stage: event.stage ?? "未提供角色", status: event.event_type,
      attempt: event.attempt_no ?? event.attempt ?? null,
      durationMs: nonnegative(event.duration_ms) ? event.duration_ms : null,
      measurement: typeof event.summary?.measurement === "string" ? event.summary.measurement : null,
    })),
  };
}
