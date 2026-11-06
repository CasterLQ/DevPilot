import { afterEach, describe, expect, it, vi } from "vitest";
import { listApprovals, proposeAction, getAction, getApproval, decideApproval, revokeApproval, canDecideApproval } from "@/services/approvals";
import { ActionPreviewSchema } from "@/types/schemas";
import { actionPreview } from "./fixtures/governance";

afterEach(() => vi.unstubAllGlobals());

function respond(value: unknown, status = 200) {
  const fetcher = vi.fn().mockImplementation(async () => new Response(JSON.stringify(value), { status }));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

describe("approval services", () => {
  it.each(["pending", "ready", "rejected", "expired", "revoked", "consumed"] as const)("serializes guard %s with server pagination and abort signal", async (state) => {
    const fetcher = respond({ approvals: [actionPreview({ execution_state: state })], total: 41, limit: 20, offset: 20 });
    const signal = new AbortController().signal;
    const result = await listApprovals("project-1", { execution_state: state, limit: 20, offset: 20 }, signal);
    const [url, init] = fetcher.mock.calls[0];
    expect(new URL(url, "http://app.test").searchParams.get("execution_state")).toBe(state);
    expect(new URL(url, "http://app.test").searchParams.get("project_id")).toBe("project-1");
    expect(init.signal).toBe(signal);
    expect(result).toMatchObject({ total: 41, limit: 20, offset: 20, approvals: [{ approval_id: "approval-1" }] });
  });

  it("keeps empty pages and the authorized total", async () => {
    respond({ approvals: [], total: 3, limit: 20, offset: 20 });
    await expect(listApprovals("project-1", { offset: 20 })).resolves.toMatchObject({ approvals: [], total: 3 });
  });

  it("sends only source_task_id and the explicit idempotency header", async () => {
    const fetcher = respond(actionPreview({ source_task_id: "source-1", source_run_id: "source-run" }), 202);
    const result = await proposeAction("source-1", "intent-1", { projectId: "project-1", userId: "alice" });
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("/api/proxy/devpilot/actions");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ source_task_id: "source-1" });
    expect(new Headers(init.headers).get("Idempotency-Key")).toBe("intent-1");
    expect(result.payload).toMatchObject({ repository: "test-org/demo", evidence: ["knowledge:project-1:guide:v1"] });
  });

  it.each(["project", "owner", "source"])("rejects a proposal from the wrong %s scope", async (scope) => {
    respond(actionPreview({ source_task_id: "source-1", ...({ project: { project_id: "other" }, owner: { user_id: "bob" }, source: { source_task_id: "other" } }[scope]) }));
    await expect(proposeAction("source-1", "intent-1", { projectId: "project-1", userId: "alice" })).rejects.toMatchObject({ status: 409 });
  });

  it("reads an approver preview without requiring private source identifiers", async () => {
    respond(actionPreview());
    const preview = await getApproval("approval-1", "project-1");
    expect(preview).not.toHaveProperty("source_task_id");
    expect(preview.user_id).toBe("alice");
    expect(preview.version).toBe(2);
    expect(preview.action_version).toBe(1);
  });

  it.each(["action", "approval", "project"])("rejects a detail response with a different %s", async (scope) => {
    respond(actionPreview(scope === "project" ? { project_id: "other" } : scope === "action" ? { action_id: "other" } : { approval_id: "other" }));
    const request = scope === "action" ? getAction("action-1", "project-1") : getApproval("approval-1", "project-1");
    await expect(request).rejects.toMatchObject({ status: 409 });
  });

  it.each(["approve", "reject", "revoke"] as const)("sends the latest guard version for %s", async (operation) => {
    const fetcher = respond(actionPreview({ execution_state: "ready", approval_status: "approved" }));
    const signal = new AbortController().signal;
    if (operation === "revoke") await revokeApproval("approval-1", 2, "project-1", signal);
    else await decideApproval("approval-1", operation, 2, "project-1", signal);
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe(`/api/proxy/devpilot/approvals/approval-1/${operation === "revoke" ? "revoke" : "decision"}`);
    expect(JSON.parse(init.body)).toEqual(operation === "revoke" ? { expected_version: 2 } : { decision: operation, expected_version: 2 });
    expect(init.signal).toBe(signal);
  });

  it.each([401, 403, 404, 409, 422, 500])("surfaces HTTP %s once without replaying a write or leaking response text", async (status) => {
    const fetcher = respond({ detail: "private upstream sentinel" }, status);
    const error = await decideApproval("approval-1", "approve", 2, "project-1").catch((error: Error) => error);
    expect(error).toMatchObject({ status });
    expect((error as Error).message).not.toContain("sentinel");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("rejects a foreign project inside an otherwise valid approval page", async () => {
    respond({ approvals: [actionPreview({ project_id: "other" })], total: 1, limit: 20, offset: 0 });
    await expect(listApprovals("project-1", {})).rejects.toMatchObject({ status: 409 });
  });

  it("requires the full frozen snapshot and validates its fields", () => {
    for (const fields of [{ payload: { title: "partial" } }, { version: 0 }, { action_version: 1.5 }, { expires_at: "tomorrow" }, { user_id: null }, { operation_id: 42 }, { content_hash: "" }]) {
      expect(ActionPreviewSchema.safeParse(actionPreview(fields)).success).toBe(false);
    }
  });

  it("preserves new states while disabling approval writes", () => {
    for (const fields of [{ execution_state: "future" }, { operation_state: "unknown" }, { approval_status: "future" }, { native_init_state: "future" }]) {
      const preview = ActionPreviewSchema.parse(actionPreview(fields));
      expect(preview).toMatchObject(fields);
      expect(canDecideApproval(preview)).toBe(false);
    }
    expect(canDecideApproval(ActionPreviewSchema.parse(actionPreview()))).toBe(true);
  });

  it("does not send a write whose signal has already been aborted", async () => {
    const fetcher = respond(actionPreview());
    const controller = new AbortController();
    controller.abort();
    await expect(decideApproval("approval-1", "approve", 2, "project-1", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("discards a response aborted while its body was being decoded", async () => {
    const controller = new AbortController();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => { controller.abort(); return actionPreview(); } }));
    await expect(getAction("action-1", "project-1", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
  });
});
