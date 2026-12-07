import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ProposalPreview } from "@/features/workspace/proposal-preview";
import { useWorkspaceStore } from "@/stores/workspace-store";
import type { GovernanceAction } from "@/types/m5-governance";
import { sourceTask } from "./fixtures/proposal";

function governanceAction(fields: Partial<GovernanceAction> = {}): GovernanceAction {
  return {
    schema_version: "1.0",
    action_id: "action-1",
    project_id: "project-1",
    requester_id: "alice",
    source_task_id: "source-1",
    source_execution_id: "exec-1",
    source_report_hash: "a".repeat(64),
    source_artifact_id: "artifact-1",
    config_version: 2,
    content_hash: "b".repeat(64),
    expires_at: "2099-12-01T00:00:00Z",
    created_at: "2026-11-17T00:00:00Z",
    state: "PENDING_APPROVAL",
    reason_code: null,
    late_cancel: false,
    task_completed: false,
    payload: {
      repository: "test-org/demo",
      title: "Retry policy",
      body: "Add bounded retries.",
      evidence: ["knowledge:project-1:guide:v1"],
      risk: "Creates one Issue.",
    },
    approval: {
      approval_id: "approval-1",
      version: 1,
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
    ...fields,
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  useWorkspaceStore.getState().reset();
  vi.unstubAllGlobals();
});

function mount(onAccessDenied?: (message: string) => void) {
  useWorkspaceStore.getState().setIdentity("alice", ["project-1", "other"], "project-1", "local");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ProposalPreview task={sourceTask()} userId="alice" projectId="project-1" onAccessDenied={onAccessDenied} />
    </QueryClientProvider>,
  );
}

function respond(override?: (url: string, init?: RequestInit) => Promise<Response> | undefined) {
  const fetcher = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
    if (url === "/api/session/csrf") return Response.json({ token: "csrf-1", header_name: "X-CSRF-TOKEN" });
    const overridden = override?.(String(url), init);
    if (overridden) return overridden;
    if (init?.method === "POST") return Response.json(governanceAction(), { status: 202 });
    return Response.json({ items: [], total: 0, limit: 1, offset: 0 });
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

async function openDialog() {
  fireEvent.click(screen.getByRole("button", { name: "创建治理提案" }));
  return await screen.findByRole("dialog", { name: "创建治理动作" });
}

it("opens through the report entry, sends one explicit M5 action POST and shows the frozen snapshot", async () => {
  const fetcher = respond();
  mount();
  expect(fetcher).not.toHaveBeenCalled();
  const dialog = await openDialog();
  fireEvent.click(await within(dialog).findByRole("button", { name: "确认创建提案" }));
  expect(await within(dialog).findByText("固定审批快照")).toBeInTheDocument();
  for (const text of ["test-org/demo", "Retry policy", "Add bounded retries.", "knowledge:project-1:guide:v1", "Creates one Issue.", "source-1", "b".repeat(64)]) {
    expect(within(dialog).getAllByText(text, { exact: false }).length).toBeGreaterThan(0);
  }
  const writes = fetcher.mock.calls.filter(([url, init]) => String(url).includes("/v1/governance/actions") && init?.method === "POST");
  expect(writes).toHaveLength(1);
  expect(JSON.parse(String(writes[0][1]?.body))).toEqual({ source_task_id: "source-1" });
});

it("locks duplicate clicks and preserves the same idempotency key on retry after 504", async () => {
  let resolvePost!: (response: Response) => void;
  let first = true;
  const fetcher = respond((url, init) => {
    if (!url.includes("/v1/governance/actions") || init?.method !== "POST") return;
    if (!first) return Promise.resolve(Response.json(governanceAction(), { status: 202 }));
    first = false;
    return new Promise((resolve) => { resolvePost = resolve; });
  });
  mount();
  await openDialog();
  const confirm = await screen.findByRole("button", { name: "确认创建提案" });
  fireEvent.click(confirm);
  fireEvent.click(confirm);
  await waitFor(() => expect(fetcher.mock.calls.filter(([url, init]) => String(url).includes("/v1/governance/actions") && init?.method === "POST")).toHaveLength(1));
  await act(async () => resolvePost(Response.json({}, { status: 504 })));
  const retry = await screen.findByRole("button", { name: "沿用本次请求重试" });
  fireEvent.click(retry);
  expect(await screen.findByText("固定审批快照")).toBeInTheDocument();
  const writes = fetcher.mock.calls.filter(([url, init]) => String(url).includes("/v1/governance/actions") && init?.method === "POST");
  expect(writes).toHaveLength(2);
  expect(new Headers(writes[0][1]?.headers).get("Idempotency-Key")).toBe(new Headers(writes[1][1]?.headers).get("Idempotency-Key"));
});

it("renders an existing source action without offering duplicate creation", async () => {
  const fetcher = respond((url, init) => {
    if (!init?.method && url.includes("/v1/governance/actions?")) {
      return Promise.resolve(Response.json({ items: [governanceAction()], total: 1, limit: 1, offset: 0 }));
    }
  });
  mount();
  await openDialog();
  expect(await screen.findByText("固定审批快照")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "确认创建提案" })).not.toBeInTheDocument();
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
});

it("aborts in-flight creation when scope changes and unmounts", async () => {
  let signal: AbortSignal | null | undefined;
  let finish!: (response: Response) => void;
  respond((url, init) => {
    if (!url.includes("/v1/governance/actions") || init?.method !== "POST") return;
    signal = init.signal;
    return new Promise((resolve) => { finish = resolve; });
  });
  const view = mount();
  await openDialog();
  fireEvent.click(await screen.findByRole("button", { name: "确认创建提案" }));
  await waitFor(() => expect(signal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("other"));
  view.unmount();
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(Response.json(governanceAction(), { status: 202 })));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("fails closed on 403 and notifies onAccessDenied", async () => {
  const onAccessDenied = vi.fn();
  respond((url) => url.includes("/v1/governance/actions?") ? Promise.resolve(Response.json({}, { status: 403 })) : undefined);
  mount(onAccessDenied);
  await openDialog();
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(onAccessDenied).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "确认创建提案" })).toBeDisabled();
});

it("does not render unsafe javascript: issue links", async () => {
  respond((url, init) => {
    if (!init?.method && url.includes("/v1/governance/actions?")) {
      return Promise.resolve(Response.json({
        items: [governanceAction({
          state: "SUCCEEDED",
          operation: { operation_id: "op-1", state: "SUCCEEDED", dispatch_count: 1, issue_number: 7, issue_url: "javascript:alert(1)", error_code: null },
        })],
        total: 1,
        limit: 1,
        offset: 0,
      }));
    }
  });
  mount();
  await openDialog();
  expect(await screen.findByText("固定审批快照")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Issue/ })).not.toBeInTheDocument();
});

it("supports Escape closing and returns keyboard focus to the report entry", async () => {
  respond();
  mount();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "创建治理提案" }));
  expect(await screen.findByRole("dialog", { name: "创建治理动作" })).toBeInTheDocument();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("button", { name: "创建治理提案" })).toHaveFocus();
});
