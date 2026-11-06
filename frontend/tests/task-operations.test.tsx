import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { GovernedTaskPanel } from "@/features/tasks/governed-task-panel";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { actionPreview, governedTask } from "./fixtures/governance";

afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); vi.useRealTimers(); });
const ready = () => actionPreview({ execution_state: "ready", approval_status: "approved" });
const pending = () => governedTask({ status: "PAUSED", reason_code: null, is_terminal: false, lifecycle: "waiting_approval", outcome: null, operation_state: "prepared", action_id: "action-1" });
function mount() {
  useWorkspaceStore.getState().setIdentity("alice", ["project-1", "project-2"], "project-1");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const renderTree = (taskId: string) => <QueryClientProvider client={client}><GovernedTaskPanel key={taskId} taskId={taskId} projectId="project-1" userId="alice" canOperate /></QueryClientProvider>;
  const view = render(renderTree("task-1"));
  return { ...view, client, switchTask: () => view.rerender(renderTree("task-2")) };
}

it("resumes explicitly once and shows an HTTP200 business failure after an approval race", async () => {
  let advanced = false;
  const fetcher = vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") { advanced = true; return new Response(JSON.stringify(governedTask())); }
    return new Response(JSON.stringify(String(url).includes("/actions/") ? ready() : advanced ? governedTask() : pending()));
  });
  vi.stubGlobal("fetch", fetcher); mount();
  fireEvent.click(await screen.findByRole("button", { name: "恢复执行" }));
  expect(await screen.findByText("approval_rejected")).toBeInTheDocument();
  expect(screen.getByText("执行失败")).toBeInTheDocument();
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
});

it("renders ledger success while native remains PAUSED and exposes late cancellation", async () => {
  const completed = governedTask({ lifecycle: "completed", status: "COMPLETED", outcome: "completed", task_completed: true, operation_state: "succeeded", late_cancel: true, issue_number: 7, issue_url: "https://github.com/test-org/demo/issues/7" });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("/actions/") ? ready() : completed))));
  mount();
  expect(await screen.findByText("已完成")).toBeInTheDocument();
  expect(screen.getByText("PAUSED")).toBeInTheDocument();
  expect(screen.getByText(/取消请求与外部成功并存/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "查看 Issue #7" })).toHaveAttribute("href", "https://github.com/test-org/demo/issues/7");
  expect(screen.queryByRole("button", { name: "恢复执行" })).not.toBeInTheDocument();
});

it("only reconciles an uncertain operation and never resumes or resends it", async () => {
  const unknown = governedTask({ is_terminal: false, outcome: null, lifecycle: "reconciliation_required", operation_state: "unknown", action_id: "action-1" });
  const fetcher = vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("/actions/") ? actionPreview({ execution_state: "consumed", operation_state: "unknown" }) : unknown)));
  vi.stubGlobal("fetch", fetcher); mount();
  const reconcile = await screen.findByRole("button", { name: "只读核对" });
  expect(screen.queryByRole("button", { name: "恢复执行" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "取消任务" })).not.toBeInTheDocument();
  fireEvent.click(reconcile);
  await waitFor(() => expect(fetcher.mock.calls.some(([url, init]) => String(url).includes("/reconcile?") && init?.method === "POST")).toBe(true));
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
});

it("parses cancellation envelope and suppresses cached data after a denied refresh", async () => {
  let cancelled = false; let denied = false;
  const task = governedTask({ lifecycle: "cancelled", outcome: "cancelled", status: "CANCELLED" });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (denied) return new Response("{}", { status: 403 });
    if (init?.method === "POST") { cancelled = true; return new Response(JSON.stringify({ cancel_result: "cancelled", task })); }
    return new Response(JSON.stringify(String(url).includes("/actions/") ? ready() : cancelled ? task : pending()));
  }));
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "取消任务" }));
  expect(await screen.findByText("已取消")).toBeInTheDocument();
  denied = true; fireEvent.click(screen.getByRole("button", { name: "刷新执行状态" }));
  await waitFor(() => expect(screen.queryByText("已取消")).not.toBeInTheDocument());
  expect(screen.queryByText("PAUSED")).not.toBeInTheDocument();
});

it("aborts a pending operation and discards late responses when selecting another task", async () => {
  let signal: AbortSignal | undefined; let finish!: (value: Response) => void;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") { signal = init.signal; return new Promise<Response>((resolve) => { finish = resolve; }); }
    const second = String(url).includes("task-2") || String(url).includes("action-2");
    return new Response(JSON.stringify(String(url).includes("/actions/") ? actionPreview({ ...ready(), action_id: second ? "action-2" : "action-1", task_id: second ? "task-2" : "task-1" }) : { ...pending(), task_id: second ? "task-2" : "task-1", action_id: second ? "action-2" : "action-1" }));
  }));
  const view = mount();
  fireEvent.click(await screen.findByRole("button", { name: "恢复执行" }));
  await waitFor(() => expect(signal).toBeDefined()); view.switchTask();
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(new Response(JSON.stringify(governedTask()))));
  await screen.findByRole("button", { name: "恢复执行" });
  expect(screen.queryByText("approval_rejected")).not.toBeInTheDocument();
});

it("polls an active task at five seconds and stops both detail queries after terminal completion", async () => {
  vi.useFakeTimers();
  let completed = false;
  const fetcher = vi.fn().mockImplementation(async (url) => new Response(JSON.stringify(String(url).includes("/actions/")
    ? actionPreview({ execution_state: completed ? "consumed" : "ready", approval_status: "approved", operation_state: completed ? "succeeded" : "prepared", is_terminal: completed, task_completed: completed })
    : completed ? governedTask({ action_id: "action-1", is_terminal: true, lifecycle: "completed", task_completed: true, operation_state: "succeeded", outcome: "completed" }) : pending())));
  vi.stubGlobal("fetch", fetcher); mount();
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  const initial = fetcher.mock.calls.length;
  completed = true;
  await act(async () => { await vi.advanceTimersByTimeAsync(5100); });
  expect(fetcher.mock.calls.length).toBeGreaterThan(initial);
  expect(screen.getByTestId("governance-business-status")).toHaveTextContent("已完成");
  const terminal = fetcher.mock.calls.length;
  await act(async () => { await vi.advanceTimersByTimeAsync(15000); });
  expect(fetcher).toHaveBeenCalledTimes(terminal);
});
