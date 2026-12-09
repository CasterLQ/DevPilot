import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApprovalCenter } from "@/features/approvals/approval-center";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import type { GovernanceAction } from "@/types/m5-governance";

vi.mock("next/navigation", () => ({ usePathname: () => "/approvals" }));
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });
function action(id = "a1", fields: Partial<GovernanceAction> = {}): GovernanceAction {
  return {
    schema_version: "1.0", action_id: id, project_id: "p1", requester_id: "requester",
    source_task_id: "t1", source_execution_id: "x1", source_report_hash: "a".repeat(64), source_artifact_id: "artifact-1",
    config_version: 2, content_hash: "b".repeat(64), expires_at: "2099-12-01T00:00:00Z", created_at: "2026-11-16T00:00:00Z",
    state: "PENDING_APPROVAL", reason_code: null, late_cancel: false, task_completed: false,
    payload: { repository: "owner/repo", title: `Issue ${id}`, body: `private-body-${id}`, evidence: ["source-1"], risk: "Creates one Issue" },
    approval: { approval_id: `approval-${id}`, version: 3, decision: "PENDING", approver_id: null, decided_at: null },
    operation: { operation_id: `op-${id}`, state: "PREPARED", dispatch_count: 0, issue_number: null, issue_url: null, error_code: null },
    ...fields,
  };
}
const page = (items: GovernanceAction[]) => ({ items, total: items.length, limit: 20, offset: 0 });
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { tenant_id: "local", user_id: "admin", projects: [{ project_id: "p1", role: "ADMIN" }, { project_id: "p2", role: "ADMIN" }],
    capabilities: { analysis: true, knowledge: true, memory: true, mcp_readonly: true, governance_backend: true, governance: true, github_writer: true } });
  useWorkspaceStore.getState().setIdentity("admin", ["p1", "p2"], "p1", "local");
  render(<QueryClientProvider client={client}><ApprovalCenter /></QueryClientProvider>);
  return client;
}

it("shows one compact empty state without empty list pagination", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(page([]))));
  mount();
  expect(await screen.findByRole("heading", { name: "暂无治理动作" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "上一页" })).not.toBeInTheDocument();
  expect(screen.queryByText("选择治理动作查看完整固定快照与审计。")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "待我审批" }));
  expect(await screen.findByRole("heading", { name: "暂无待你审批的动作" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "待我审批" })).toHaveAttribute("aria-selected", "true");
});

it("hides cached snapshots after the list refresh loses access", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn(async (input: string) => input.includes("/audit?") ? Response.json(page([])) : Response.json(denied ? {} : page([action()]), { status: denied ? 403 : 200 })));
  const client = mount();
  await screen.findByText("private-body-a1");
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "刷新治理账本" }));
  await waitFor(() => expect(screen.queryByText("private-body-a1")).not.toBeInTheDocument());
  expect(client.getQueryCache().findAll({ queryKey: scopedQueryKey("admin", "p1") }).every((q) => q.state.data === undefined)).toBe(true);
});

it("hides a snapshot when its audit request discovers revoked access", async () => {
  vi.stubGlobal("fetch", vi.fn(async (input: string) => input.includes("/audit?") ? Response.json({}, { status: 403 }) : Response.json(page([action()]))));
  mount();
  await screen.findByRole("button", { name: "重新检查权限" });
  expect(screen.queryByText("private-body-a1")).not.toBeInTheDocument();
});

it("aborts a decision on project switch and never restores the old cache from a late result", async () => {
  let signal: AbortSignal | undefined;
  let finish!: (response: Response) => void;
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    if (input === "/api/session/csrf") return Response.json({ token: "test-csrf", header_name: "X-CSRF-TOKEN" });
    if (input.endsWith("/decision")) { signal = init?.signal ?? undefined; return new Promise<Response>((resolve) => { finish = resolve; }); }
    if (input.includes("/audit?")) return Response.json(page([]));
    return Response.json(page(input.includes("project_id=p2") ? [] : [action()]));
  }));
  const client = mount();
  await screen.findByText("private-body-a1");
  fireEvent.click(screen.getByRole("tab", { name: "待我审批" }));
  fireEvent.click(await screen.findByRole("button", { name: "批准" }));
  await waitFor(() => expect(signal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("p2"));
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(Response.json(action("a1", { state: "APPROVED" }))));
  expect(screen.queryByText("private-body-a1")).not.toBeInTheDocument();
  expect(client.getQueryCache().findAll({ queryKey: scopedQueryKey("admin", "p1") }).every((q) => q.state.data === undefined)).toBe(true);
});

it("does not offer approval for an expired snapshot or an unknown operation state", async () => {
  const expired = action("expired", { expires_at: "2020-01-01T00:00:00Z" });
  const unknown = action("unknown", { operation: { ...action().operation, state: "FUTURE_STATE" } });
  vi.stubGlobal("fetch", vi.fn(async (input: string) => Response.json(input.includes("/audit?") ? page([]) : page([expired, unknown]))));
  mount();
  await screen.findByText("private-body-expired");
  fireEvent.click(screen.getByRole("tab", { name: "待我审批" }));
  await screen.findByText("private-body-expired");
  expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Issue unknown/ }));
  await screen.findByText("private-body-unknown");
  expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
});
