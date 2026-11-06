import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ApprovalCenter } from "@/features/approvals/approval-center";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { actionPreview, governedTask } from "./fixtures/governance";

vi.mock("next/navigation", () => ({ usePathname: () => "/approvals" }));

afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });

function mount(userId = "reviewer", roles = ["approver"]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(["identity"], { user_id: userId, projects: [{ project_id: "project-1", roles }, { project_id: "project-2", roles }] });
  useWorkspaceStore.getState().setIdentity(userId, ["project-1", "project-2"], "project-1");
  render(<QueryClientProvider client={client}><ApprovalCenter /></QueryClientProvider>);
  return client;
}

it("hides cached private previews after a denied list refresh", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("approvals?")
    ? denied ? {} : { approvals: [actionPreview()], total: 1, limit: 50, offset: 0 }
    : actionPreview()), { status: denied ? 403 : 200 })));
  const client = mount();
  expect(await screen.findByRole("heading", { name: "Retry policy" })).toBeInTheDocument();
  denied = true;
  await act(async () => { await client.invalidateQueries(); });
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Retry policy" })).not.toBeInTheDocument());
  expect(client.getQueryData(scopedQueryKey("reviewer", "project-1", "approval", "approval-1"))).toBeUndefined();
});

it("removes owner task and action caches when approval access is revoked", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => {
    if (denied && String(url).includes("approvals?")) return new Response("{}", { status: 403 });
    return new Response(JSON.stringify(String(url).includes("approvals?")
      ? { approvals: [actionPreview()], total: 1, limit: 20, offset: 0 }
      : String(url).includes("/tasks/") ? governedTask({ is_terminal: false, outcome: null, lifecycle: "waiting_approval", action_id: "action-1" }) : actionPreview()));
  }));
  const client = mount("alice", ["developer"]);
  await screen.findByTestId("governance-business-status");
  client.setQueryData(scopedQueryKey("alice", "project-1", "action", "action-1"), actionPreview());
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "刷新审批列表" }));
  await waitFor(() => expect(screen.queryByTestId("governance-business-status")).not.toBeInTheDocument());
  expect(client.getQueryData(scopedQueryKey("alice", "project-1", "task", "task-1"))).toBeUndefined();
  expect(client.getQueryData(scopedQueryKey("alice", "project-1", "action", "action-1"))).toBeUndefined();
});

it("shows cancellation race and verified Issue together to a non-owner approver", async () => {
  const current = actionPreview({ execution_state: "consumed", operation_state: "succeeded", is_terminal: true, task_completed: true, late_cancel: true, issue_number: 7, issue_url: "https://github.com/test-org/demo/issues/7" });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [current], total: 1, limit: 20, offset: 0 } : current))));
  mount();
  expect(await screen.findByRole("link", { name: "查看 Issue #7" })).toBeInTheDocument();
  expect(screen.getByText(/取消请求与外部成功并存/)).toBeInTheDocument();
});

it("filters guard states with pagination and resets offset on a new filter", async () => {
  const fetcher = vi.fn().mockImplementation(async (url) => {
    const query = new URL(url, "http://app.test").searchParams;
    return new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [actionPreview({ execution_state: query.get("execution_state") ?? "pending" })], total: 41, limit: 20, offset: Number(query.get("offset")) } : actionPreview()));
  });
  vi.stubGlobal("fetch", fetcher); mount();
  fireEvent.click(await screen.findByRole("button", { name: "下一页" }));
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes("offset=20"))).toBe(true));
  fireEvent.change(screen.getByLabelText("审批状态筛选"), { target: { value: "ready" } });
  await waitFor(() => {
    const calls = fetcher.mock.calls.filter(([url]) => String(url).includes("approvals?"));
    const query = new URL(calls.at(-1)![0], "http://app.test").searchParams;
    expect(query.get("execution_state")).toBe("ready"); expect(query.get("offset")).toBe("0");
  });
});

it("prevents self-review and sends revocation using the guard version", async () => {
  const writes: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") { writes.push(JSON.parse(init.body)); return new Response(JSON.stringify(actionPreview({ execution_state: "revoked" }))); }
    return new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [actionPreview()], total: 1, limit: 20, offset: 0 } : actionPreview()));
  }));
  mount("alice", ["approver"]);
  expect(await screen.findByText("申请人不能审批自己的提案")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "撤销审批" }));
  await waitFor(() => expect(writes).toEqual([{ expected_version: 2 }]));
});

it("reconciles an approver's constrained preview without requesting another user's private task", async () => {
  const current = actionPreview({ execution_state: "consumed", operation_state: "unknown" });
  const fetcher = vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [current], total: 1, limit: 20, offset: 0 } : current)));
  vi.stubGlobal("fetch", fetcher); mount();
  fireEvent.click(await screen.findByRole("button", { name: "只读核对" }));
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes("/reconcile?"))).toBe(true));
  expect(fetcher.mock.calls.filter(([url]) => /\/tasks\/task-1(?:\?|\/events)/.test(String(url)))).toHaveLength(0);
});

it("refreshes only the approval preview after an owner-approver receives a task reconcile union", async () => {
  const current = actionPreview({ execution_state: "consumed", operation_state: "unknown" });
  const fetcher = vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") return new Response(JSON.stringify({ task_id: "task-1", run_id: "run-1", session_id: "session-1", project_id: "project-1", status: "COMPLETED", task_completed: true, outcome: "completed", content: null, events: [] }));
    return new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [current], total: 1, limit: 20, offset: 0 } : current));
  });
  vi.stubGlobal("fetch", fetcher); mount("alice", ["approver"]);
  fireEvent.click(await screen.findByRole("button", { name: "只读核对" }));
  await waitFor(() => expect(fetcher.mock.calls.filter(([url]) => String(url).endsWith("/approvals/approval-1")).length).toBeGreaterThan(1));
  expect(screen.queryByText("核对授权视图已变化，请重新读取")).not.toBeInTheDocument();
  expect(fetcher.mock.calls.filter(([url]) => /\/tasks\/task-1(?:\?|\/events)/.test(String(url)))).toHaveLength(0);
});

it("exposes explicit refresh for a GET conflict instead of falling back to a stale snapshot", async () => {
  let conflict = true;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => String(url).includes("approvals?")
    ? new Response(JSON.stringify({ approvals: [actionPreview()], total: 1, limit: 50, offset: 0 }))
    : new Response(JSON.stringify(conflict ? {} : actionPreview({ version: 3 })), { status: conflict ? 409 : 200 })));
  mount();
  const refresh = await screen.findByRole("button", { name: "刷新审批详情" });
  expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
  conflict = false;
  fireEvent.click(refresh);
  expect(await screen.findByRole("button", { name: "批准" })).toBeEnabled();
});

it("refreshes a conflicted decision but requires another explicit click with the new version", async () => {
  let version = 2;
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") {
      bodies.push(JSON.parse(init.body)); version = 3;
      return new Response("{}", { status: 409 });
    }
    const preview = actionPreview({ version });
    return new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [preview], total: 1, limit: 50, offset: 0 } : preview));
  }));
  const client = mount();
  fireEvent.click(await screen.findByRole("button", { name: "批准" }));
  await waitFor(() => expect(client.getQueryData(scopedQueryKey("reviewer", "project-1", "approval", "approval-1"))).toMatchObject({ version: 3 }));
  expect(bodies).toEqual([{ decision: "approve", expected_version: 2 }]);
  fireEvent.click(screen.getByRole("button", { name: "批准" }));
  await waitFor(() => expect(bodies).toEqual([{ decision: "approve", expected_version: 2 }, { decision: "approve", expected_version: 3 }]));
});

it("aborts a pending decision on project switch and discards the late response", async () => {
  let postSignal: AbortSignal | undefined;
  let finishPost: (response: Response) => void = () => undefined;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") {
      postSignal = init.signal;
      return await new Promise<Response>((resolve) => { finishPost = resolve; });
    }
    const projectId = String(url).includes("project-2") || String(url).includes("approval-2") ? "project-2" : "project-1";
    const preview = actionPreview({ project_id: projectId, approval_id: projectId === "project-2" ? "approval-2" : "approval-1", action_id: projectId === "project-2" ? "action-2" : "action-1", payload: { ...actionPreview().payload, title: projectId } });
    return new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [preview], total: 1, limit: 50, offset: 0 } : preview));
  }));
  const client = mount();
  fireEvent.click(await screen.findByRole("button", { name: "批准" }));
  await waitFor(() => expect(postSignal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("project-2"));
  expect(await screen.findByRole("heading", { name: "project-2" })).toBeInTheDocument();
  expect(postSignal?.aborted).toBe(true);
  await act(async () => { finishPost(new Response(JSON.stringify(actionPreview({ execution_state: "ready" })))); });
  expect(screen.getByRole("heading", { name: "project-2" })).toBeInTheDocument();
  expect(client.getQueryData(scopedQueryKey("reviewer", "project-2", "approval", "approval-1"))).toBeUndefined();
});

it("hides decision controls for an unknown operation state", async () => {
  const preview = actionPreview({ operation_state: "future-state" });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("approvals?") ? { approvals: [preview], total: 1, limit: 50, offset: 0 } : preview))));
  mount();
  expect(await screen.findByRole("heading", { name: "Retry policy" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "批准" })).not.toBeInTheDocument();
});

it("aborts a pending decision when switching to another approval detail", async () => {
  let signal: AbortSignal | undefined;
  let finish: (response: Response) => void = () => undefined;
  const second = actionPreview({ action_id: "action-2", approval_id: "approval-2", payload: { ...actionPreview().payload, title: "Second proposal" } });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") {
      signal = init.signal;
      return await new Promise<Response>((resolve) => { finish = resolve; });
    }
    return new Response(JSON.stringify(String(url).includes("approvals?")
      ? { approvals: [actionPreview(), second], total: 2, limit: 50, offset: 0 }
      : String(url).includes("approval-2") ? second : actionPreview()));
  }));
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "批准" }));
  await waitFor(() => expect(signal).toBeDefined());
  fireEvent.click(screen.getByRole("button", { name: /Second proposal/ }));
  expect(await screen.findByRole("heading", { name: "Second proposal" })).toBeInTheDocument();
  expect(signal?.aborted).toBe(true);
  await act(async () => { finish(new Response("{}", { status: 409 })); });
  expect(screen.queryByText("状态已变化，请刷新后重试")).not.toBeInTheDocument();
});
