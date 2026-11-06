import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ProposalPreview } from "@/features/workspace/proposal-preview";
import { ProposalSnapshot } from "@/features/workspace/proposal-snapshot";
import { getOrCreateProposalIntent, markProposalSubmitted, rememberProposalAction, clearProposalIntents } from "@/services/action-intent";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { actionPreview } from "./fixtures/governance";
import { sourceTask } from "./fixtures/proposal";

const scope = { userId: "alice", projectId: "project-1", sourceTaskId: "source-1" };
const preview = (fields = {}) => actionPreview({ source_task_id: "source-1", source_run_id: "source-run", ...fields });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); clearProposalIntents(); sessionStorage.clear(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });

function mount() {
  useWorkspaceStore.getState().setIdentity("alice", ["project-1", "other"], "project-1");
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}><ProposalPreview task={sourceTask()} userId="alice" projectId="project-1" /></QueryClientProvider>);
}
function respond(override?: (url: string, init?: RequestInit) => Promise<Response> | undefined) {
  const fetcher = vi.fn().mockImplementation(async (url, init) => {
    const overridden = override?.(String(url), init);
    if (overridden) return overridden;
    return new Response(JSON.stringify(String(url).includes("/approvals?") ? { approvals: [], total: 0, limit: 100, offset: 0 } : preview()), { status: init?.method === "POST" ? 202 : 200 });
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
async function open() { fireEvent.click(screen.getByRole("button", { name: "创建治理提案" })); return await screen.findByRole("dialog", { name: "治理提案" }); }

it("opens through the report entry, sends one explicit intent and shows the entire frozen preview", async () => {
  const fetcher = respond();
  mount();
  expect(fetcher).not.toHaveBeenCalled();
  const dialog = await open();
  expect(await within(dialog).findByRole("button", { name: "确认创建提案" })).toBeEnabled();
  fireEvent.click(within(dialog).getByRole("button", { name: "确认创建提案" }));
  expect(await within(dialog).findByText("等待审批")).toBeInTheDocument();
  for (const text of ["test-org/demo", "Retry policy", "Add bounded retries.", "knowledge:project-1:guide:v1", "Creates one Issue.", "action-1", "approval-1", "operation-1", "source-1", "source-run", preview().content_hash]) expect(within(dialog).getAllByText(text, { exact: false }).length).toBeGreaterThan(0);
  expect(within(dialog).getByRole("link", { name: "前往审批中心" })).toHaveAttribute("href", "/approvals");
  expect(within(dialog).getByRole("link", { name: "查看治理任务" })).toHaveAttribute("href", "/workspace?project=project-1&task=task-1");
  const writes = fetcher.mock.calls.filter(([, init]) => init?.method === "POST");
  expect(writes).toHaveLength(1);
  expect(JSON.parse(writes[0][1].body)).toEqual({ source_task_id: "source-1" });
});

it("locks duplicate clicks and preserves the key after a lost response", async () => {
  let resolvePost!: (response: Response) => void;
  let first = true;
  const fetcher = respond((_url, init) => {
    if (init?.method !== "POST") return;
    if (!first) return Promise.resolve(new Response(JSON.stringify(preview()), { status: 202 }));
    first = false;
    return new Promise((resolve) => { resolvePost = resolve; });
  });
  mount(); await open();
  const confirm = await screen.findByRole("button", { name: "确认创建提案" });
  fireEvent.click(confirm); fireEvent.click(confirm);
  await waitFor(() => expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1));
  await act(async () => resolvePost(new Response("{}", { status: 504 })));
  expect(await screen.findByText(/结果待确认/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "沿用原意图重试" }));
  expect(await screen.findByText("等待审批")).toBeInTheDocument();
  const writes = fetcher.mock.calls.filter(([, init]) => init?.method === "POST");
  expect(new Headers(writes[0][1].headers).get("Idempotency-Key")).toBe(new Headers(writes[1][1].headers).get("Idempotency-Key"));
});

it("restores an uncertain saved intent without an automatic POST", async () => {
  const key = getOrCreateProposalIntent(scope); markProposalSubmitted(scope);
  const fetcher = respond();
  mount(); await open();
  expect(await screen.findByRole("button", { name: "沿用原意图重试" })).toBeEnabled();
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "沿用原意图重试" }));
  expect(await screen.findByText("等待审批")).toBeInTheDocument();
  const [, init] = fetcher.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(new Headers(init.headers).get("Idempotency-Key")).toBe(key);
});

it("reads a known action or an existing source proposal before allowing another creation", async () => {
  getOrCreateProposalIntent(scope); rememberProposalAction(scope, "action-1");
  let fetcher = respond();
  let view = mount(); await open();
  expect(await screen.findByText("等待审批")).toBeInTheDocument();
  expect(fetcher.mock.calls.some(([url]) => String(url).includes("/actions/action-1"))).toBe(true);
  view.unmount(); clearProposalIntents();
  fetcher = respond((url) => url.includes("/approvals?") ? Promise.resolve(new Response(JSON.stringify({ approvals: [preview()], total: 1, limit: 100, offset: 0 }))) : undefined);
  view = mount(); await open();
  expect(await screen.findByText("等待审批")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "确认创建提案" })).not.toBeInTheDocument();
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
});

it("discloses storage recovery limits while retaining the current-page intent", async () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("disabled"); });
  respond((_url, init) => init?.method === "POST" ? Promise.resolve(new Response("{}", { status: 502 })) : undefined);
  mount(); await open();
  fireEvent.click(await screen.findByRole("button", { name: "确认创建提案" }));
  expect(await screen.findByText(/浏览器存储不可用/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "沿用原意图重试" })).toBeEnabled();
});

it("clears preview and stops old responses when the scope changes", async () => {
  let signal: AbortSignal | null | undefined;
  let finish!: (response: Response) => void;
  respond((_url, init) => { if (init?.method !== "POST") return; signal = init.signal; return new Promise((resolve) => { finish = resolve; }); });
  const view = mount(); await open();
  fireEvent.click(await screen.findByRole("button", { name: "确认创建提案" }));
  await waitFor(() => expect(signal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("other"));
  view.unmount();
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(new Response(JSON.stringify(preview()), { status: 202 })));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("shows an expired snapshot without allowing another creation or rendering unsafe issue links", async () => {
  respond((url) => url.includes("/approvals?") ? Promise.resolve(new Response(JSON.stringify({ approvals: [preview({ expires_at: 1, execution_state: "expired", issue_url: "javascript:alert(1)" })], total: 1, limit: 100, offset: 0 }))) : undefined);
  mount(); await open();
  expect(await screen.findByText("提案已过期")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "确认创建提案" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /Issue/ })).not.toBeInTheDocument();
});

it("fails closed on 403 or a preview bound to a different source task", async () => {
  respond(() => Promise.resolve(new Response("{}", { status: 403 })));
  const first = mount(); await open();
  expect(await screen.findByText("当前账号没有执行此操作的权限")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "确认创建提案" })).not.toBeInTheDocument();
  first.unmount(); getOrCreateProposalIntent(scope); rememberProposalAction(scope, "action-1");
  respond(() => Promise.resolve(new Response(JSON.stringify(preview({ source_task_id: "other" })))));
  mount(); await open();
  expect(await screen.findByText(/作用域不一致/)).toBeInTheDocument();
  expect(screen.queryByText("Creates one Issue.")).not.toBeInTheDocument();
});

it("supports Escape closing and returns keyboard focus to the report entry", async () => {
  respond(); mount();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "创建治理提案" }));
  expect(await screen.findByRole("dialog", { name: "治理提案" })).toBeInTheDocument();
  await user.keyboard("{Escape}");
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("button", { name: "创建治理提案" })).toHaveFocus();
});

it("updates the expiry label when a later refresh returns a snapshot whose deadline has passed", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(1_800_000_000_000);
  const view = render(<ProposalSnapshot preview={preview({ expires_at: 1_800_000_010 })} />);
  vi.setSystemTime(1_800_000_020_000);
  view.rerender(<ProposalSnapshot preview={preview({ expires_at: 1_800_000_015 })} />);
  await act(async () => { vi.runOnlyPendingTimers(); });
  expect(screen.getByText("提案已过期")).toBeInTheDocument();
});
