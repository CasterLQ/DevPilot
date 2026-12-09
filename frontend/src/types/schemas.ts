import { z } from "zod";
import { ControlIdentitySchema } from "./identity";

export const TaskEventSchema = z.object({
  event_id: z.string(), task_id: z.string(), run_id: z.string().optional(),
  timestamp: z.union([z.number(), z.string()]), event_type: z.string().optional(),
  workflow_id: z.string().optional(), attempt_no: z.number().optional(), sequence: z.number().optional(),
  usage: z.record(z.string(), z.unknown()).optional(), estimated_tokens: z.number().optional(),
  source_refs: z.array(z.unknown()).optional(), summary: z.record(z.string(), z.unknown()).optional(),
}).passthrough();

export const TaskViewSchema = z.object({
  task_id: z.string(), run_id: z.string(), session_id: z.string(), project_id: z.string(),
  status: z.string(), outcome: z.string().nullable(), task_completed: z.boolean(),
  content: z.record(z.string(), z.unknown()).nullable(),
  events: z.array(TaskEventSchema).default([]),
  lifecycle: z.string().nullable().optional(), native_status: z.string().nullable().optional(),
  is_terminal: z.boolean().optional(), reason_code: z.string().nullable().optional(),
  operation_state: z.string().nullable().optional(), issue_number: z.number().nullable().optional(),
  issue_url: z.string().nullable().optional(), late_cancel: z.boolean().optional(),
  cursor: z.string().nullable().optional(), sequence: z.number().nullable().optional(),
  last_sequence: z.number().nullable().optional(), workflow_id: z.string().nullable().optional(),
  attempt: z.number().nullable().optional(), attempt_no: z.number().nullable().optional(),
  kind: z.string().optional(), action_id: z.string().nullable().optional(),
  approval_id: z.string().nullable().optional(), operation_id: z.string().nullable().optional(),
}).passthrough();

export const CancelResponseSchema = z.object({ cancel_result: z.string(), task: TaskViewSchema }).passthrough();

export const ActionPreviewSchema = z.object({
  action_id: z.string().min(1), task_id: z.string().min(1), user_id: z.string().min(1),
  project_id: z.string().min(1), approval_id: z.string().min(1), operation_id: z.string().min(1),
  version: z.number().int().positive(), action_version: z.number().int().positive(),
  source_task_id: z.string().optional(), source_run_id: z.string().optional(),
  payload: z.object({
    repository: z.string().min(1), title: z.string().min(1), body: z.string().min(1),
    evidence: z.array(z.string().min(1)).min(1), risk: z.string().min(1),
  }).passthrough(),
  content_hash: z.string().min(1), expires_at: z.number().nonnegative(),
  native_init_state: z.string(), approval_status: z.string(), execution_state: z.string(),
  approver_id: z.string().nullable(), status: z.string(), lifecycle: z.string(), is_terminal: z.boolean(),
  kind: z.string(), native_status: z.string().nullable(),
  operation_state: z.string().nullable(), issue_number: z.number().int().positive().nullable(),
  issue_url: z.string().nullable(), late_cancel: z.boolean(),
  outcome: z.string().nullable(), reason_code: z.string().nullable(), task_completed: z.boolean(),
}).passthrough();

const paginationShape = {
  total: z.number().int().nonnegative(), limit: z.number().int().min(1).max(100),
  offset: z.number().int().nonnegative(),
};

export const ApprovalPageSchema = z.object({ approvals: z.array(ActionPreviewSchema), ...paginationShape });

export const TaskSummarySchema = z.object({
  task_id: z.string().min(1), run_id: z.string().min(1), session_id: z.string().min(1),
  project_id: z.string().min(1), workflow_id: z.string().min(1), status: z.string(),
  lifecycle: z.string(), started_at: z.number().nonnegative(), summary: z.string(),
});

export const TaskPageSchema = z.object({ items: z.array(TaskSummarySchema), ...paginationShape });

// Keep existing page props usable during migration, with Java role values.
export const CurrentIdentitySchema = ControlIdentitySchema.transform((identity) => ({
  ...identity,
  projects: identity.projects.map((project) => ({ ...project, roles: [project.role] })),
}));
