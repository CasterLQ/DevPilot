import { afterEach, expect, it, vi } from "vitest";
import { apiJson } from "@/services/api-client";
import {
  decideGovernanceApproval,
  createGovernanceAction,
} from "@/services/m5-governance";
import { DiagnosticsSchema, QuotaSummarySchema } from "@/types/m6-operations";
import type { GovernanceAction } from "@/types/m5-governance";

vi.mock("@/services/api-client", () => ({ apiJson: vi.fn() }));
afterEach(() => vi.resetAllMocks());

function action(fields: Partial<GovernanceAction> = {}): GovernanceAction {
  return {
    schema_version: "1.0",
    action_id: "action-1",
    project_id: "project-1",
    requester_id: "analyst",
    source_task_id: "task-1",
    source_execution_id: "execution-1",
    source_report_hash: "a".repeat(64),
    source_artifact_id: "artifact-1",
    config_version: 2,
    content_hash: "b".repeat(64),
    expires_at: "2026-12-01T00:00:00Z",
    state: "PENDING_APPROVAL",
    reason_code: null,
    late_cancel: false,
    created_at: "2026-11-16T00:00:00Z",
    payload: {
      repository: "owner/repo",
      title: "Issue",
      body: "Fixed text",
      evidence: ["source-1"],
      risk: "Creates one Issue",
    },
    approval: {
      approval_id: "approval-1",
      version: 3,
      decision: "PENDING",
      approver_id: null,
      decided_at: null,
    },
    operation: {
      operation_id: "operation-1",
      state: "PREPARED",
      dispatch_count: 0,
      issue_number: null,
      issue_url: null,
      error_code: null,
    },
    task_completed: false,
    ...fields,
  };
}

it("creates an action with the source task and stable idempotency key", async () => {
  vi.mocked(apiJson).mockResolvedValueOnce(action());
  await createGovernanceAction("task-1", "project-1", "same-request");
  const [path, init] = vi.mocked(apiJson).mock.calls[0];
  expect(path).toBe("/api/proxy/v1/governance/actions");
  expect(new Headers(init?.headers).get("Idempotency-Key")).toBe(
    "same-request",
  );
  expect(JSON.parse(String(init?.body))).toEqual({ source_task_id: "task-1" });
});

it("submits the exact approval version and content hash to the backend action identifier", async () => {
  vi.mocked(apiJson).mockResolvedValueOnce(action({ state: "APPROVED" }));
  await decideGovernanceApproval(action(), "APPROVED", "project-1");
  const [path, init] = vi.mocked(apiJson).mock.calls[0];
  expect(path).toBe("/api/proxy/v1/governance/approvals/approval-1/decision");
  expect(JSON.parse(String(init?.body))).toEqual({
    expected_version: 3,
    expected_hash: "b".repeat(64),
    decision: "APPROVED",
  });
});

it("preserves held and unknown quota reservations and nullable project DLQ coverage", () => {
  const quota = QuotaSummarySchema.parse({
    window: "UTC_calendar_day",
    quota_day: "2026-11-16",
    buckets: [
      {
        scope: "TENANT",
        token_limit: 1000,
        charged_or_held_tokens: 800,
        remaining_tokens: 200,
      },
      {
        scope: "PROJECT",
        token_limit: 400,
        charged_or_held_tokens: 400,
        remaining_tokens: 0,
      },
    ],
    reservations: [
      { state: "UNKNOWN", count: 2 },
      { state: "SETTLED", count: 4 },
    ],
    unknown_policy: "retain_reservation_no_automatic_refund",
  });
  expect(quota.buckets[1].remaining_tokens).toBe(0);
  const diagnostics = DiagnosticsSchema.parse({
    project_id: "project-1",
    engine: { status: "ready" },
    quota,
    dlq: {
      project_message_count: null,
      coverage: "project_attribution_unavailable_use_host_diagnose",
    },
    tasks: [],
    outbox: [],
    webhook: [],
  });
  expect(diagnostics.dlq.project_message_count).toBeNull();
});
