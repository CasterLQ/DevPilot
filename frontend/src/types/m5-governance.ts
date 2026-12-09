import { z } from "zod";

const timestamp = z.union([z.string(), z.number()]);
export const GovernanceActionSchema = z
  .object({
    schema_version: z.literal("1.0"),
    action_id: z.string().min(1),
    project_id: z.string().min(1),
    requester_id: z.string().min(1),
    source_task_id: z.string().min(1),
    source_execution_id: z.string().min(1),
    source_report_hash: z.string().min(1),
    source_artifact_id: z.string().min(1),
    config_version: z.number().int().positive(),
    content_hash: z.string().regex(/^[a-f0-9]{64}$/i),
    expires_at: timestamp,
    state: z.string(),
    reason_code: z.string().nullable(),
    late_cancel: z.boolean(),
    created_at: timestamp,
    payload: z.object({
      repository: z.string().min(1),
      title: z.string().min(1),
      body: z.string().min(1),
      evidence: z.array(z.string()),
      risk: z.string().min(1),
    }),
    approval: z.object({
      approval_id: z.string().min(1),
      version: z.number().int().positive(),
      decision: z.string(),
      approver_id: z.string().nullable(),
      decided_at: timestamp.nullable(),
    }),
    operation: z.object({
      operation_id: z.string().min(1),
      state: z.string(),
      dispatch_count: z.number().int().nonnegative(),
      issue_number: z.number().int().positive().nullable(),
      issue_url: z.string().url().nullable(),
      error_code: z.string().nullable(),
    }),
    task_completed: z.boolean(),
  })
  .passthrough();
export const GovernanceActionPageSchema = z.object({
  items: z.array(GovernanceActionSchema),
  total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100),
  offset: z.number().int().nonnegative(),
});
export const GovernanceAuditPageSchema = z.object({
  items: z.array(
    z
      .object({
        audit_id: z.string(),
        actor_id: z.string(),
        event_type: z.string(),
        detail: z.union([z.record(z.string(), z.unknown()), z.string()]),
        created_at: timestamp,
      })
      .passthrough(),
  ),
  total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100),
  offset: z.number().int().nonnegative(),
});
export type GovernanceAction = z.infer<typeof GovernanceActionSchema>;
export type GovernanceActionPage = z.infer<typeof GovernanceActionPageSchema>;
export type GovernanceAuditPage = z.infer<typeof GovernanceAuditPageSchema>;
