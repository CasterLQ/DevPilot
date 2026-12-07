import { z } from "zod";

export const QuotaSummarySchema = z.object({
  window: z.literal("UTC_calendar_day"),
  quota_day: z.string(),
  buckets: z.array(
    z.object({
      scope: z.enum(["TENANT", "PROJECT"]),
      token_limit: z.number().int().nonnegative(),
      charged_or_held_tokens: z.number().int().nonnegative(),
      remaining_tokens: z.number().int().nonnegative(),
    }),
  ),
  reservations: z.array(
    z.object({ state: z.string(), count: z.number().int().nonnegative() }),
  ),
  unknown_policy: z.string(),
});

export const DiagnosticsSchema = z.object({
  project_id: z.string(),
  engine: z.record(z.string(), z.unknown()),
  quota: QuotaSummarySchema,
  dlq: z.object({
    project_message_count: z.number().int().nonnegative().nullable(),
    coverage: z.string(),
  }),
  tasks: z.array(
    z.object({ lifecycle: z.string(), count: z.number().int().nonnegative() }),
  ),
  outbox: z.array(
    z.object({
      status: z.string(),
      count: z.number().int().nonnegative(),
      maximum_attempts: z.number().int().nonnegative().nullable(),
    }),
  ),
  webhook: z.array(
    z.object({ status: z.string(), count: z.number().int().nonnegative() }),
  ),
});
export type QuotaSummary = z.infer<typeof QuotaSummarySchema>;
export type Diagnostics = z.infer<typeof DiagnosticsSchema>;
