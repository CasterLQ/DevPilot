import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TaskCenter } from "@/features/tasks/task-center";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { governedTask } from "./fixtures/governance";

vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await import("react");
  return {
    usePathname: () => "/tasks",
    useSearchParams: () => new URLSearchParams(useSyncExternalStore(
      (callback) => { window.addEventListener("popstate", callback); return () => window.removeEventListener("popstate", callback); },
      () => window.location.search,
    )),
  };
});
beforeEach(() => {
  window.history.replaceState(null, "", "/tasks");
  vi.spyOn(window.history, "pushState").mockImplementation((data, unused, url) => {
    window.history.replaceState(data, unused, url);
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
});
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { user_id: "alice", projects: [{ project_id: "project-1", roles: ["developer"] }, { project_id: "project-2", roles: ["viewer"] }] });
  useWorkspaceStore.getState().setIdentity("alice", ["project-1", "project-2"], "project-1");
  render(<QueryClientProvider client={client}><TaskCenter /></QueryClientProvider>);
  return client;
}

it("submits combined dates and restores URL paging, preserving the total on an empty page", async () => {
  const fetcher = vi.fn().mockImplementation(async (url) => {
    const params = new URL(url, "http://app.test").searchParams;
    return new Response(JSON.stringify({ items: [], total: params.get("offset") === "20" ? 1 : 21, limit: 20, offset: Number(params.get("offset") ?? 0) }));
  });
  vi.stubGlobal("fetch", fetcher); mount();
  fireEvent.change(screen.getByLabelText("搜索任务"), { target: { value: "%_ 中文" } });
  fireEvent.change(screen.getByLabelText("任务状态"), { target: { value: "completed" } });
  fireEvent.change(screen.getByLabelText("工作流"), { target: { value: "devpilot-analysis" } });
  fireEvent.change(screen.getByLabelText("创建时间起点"), { target: { value: "2026-11-06T10:00" } });
  fireEvent.change(screen.getByLabelText("创建时间终点"), { target: { value: "2026-11-06T09:00" } });
  fireEvent.click(screen.getByRole("button", { name: "应用筛选" }));
  expect(await screen.findByText("开始时间必须早于结束时间")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "清除筛选" }));
  expect(screen.getByLabelText("搜索任务")).toHaveValue("");
  expect(screen.queryByText("开始时间必须早于结束时间")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("搜索任务"), { target: { value: "%_ 中文" } });
  fireEvent.change(screen.getByLabelText("任务状态"), { target: { value: "completed" } });
  fireEvent.change(screen.getByLabelText("工作流"), { target: { value: "devpilot-analysis" } });
  fireEvent.change(screen.getByLabelText("创建时间起点"), { target: { value: "2026-11-06T10:00" } });
  fireEvent.change(screen.getByLabelText("创建时间终点"), { target: { value: "2026-11-06T11:00" } });
  fireEvent.click(screen.getByRole("button", { name: "应用筛选" }));
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes("started_from="))).toBe(true));
  const query = new URLSearchParams(window.location.search);
  expect(query.get("q")).toBe("%_ 中文");
  expect(Number(query.get("started_from"))).toBe(new Date("2026-11-06T10:00").getTime() / 1000);
  fireEvent.click(await screen.findByRole("button", { name: "下一页" }));
  expect(await screen.findByText("本页没有任务，共 1 条" )).toBeInTheDocument();
  expect(new URLSearchParams(window.location.search).get("offset")).toBe("20");
  expect(screen.getByRole("button", { name: "上一页" })).toBeEnabled();
});

it("retries GET conflict once and clears list and details on a denied page", async () => {
  let denied = false; let calls = 0;
  const fetcher = vi.fn().mockImplementation(async () => {
    calls++;
    if (denied) return new Response("{}", { status: 403 });
    if (calls === 1) return new Response("{}", { status: 409 });
    return new Response(JSON.stringify({ items: [{ task_id: "task-1", run_id: "run-1", session_id: "session-1", project_id: "project-1", workflow_id: "devpilot-analysis", status: "COMPLETED", lifecycle: "completed", started_at: 1, summary: "private-list-sentinel" }], total: 21, limit: 20, offset: 0 }));
  });
  vi.stubGlobal("fetch", fetcher); const client = mount();
  await screen.findByText("private-list-sentinel");
  expect(calls).toBe(2);
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByRole("alert");
  expect(screen.queryByText("private-list-sentinel")).not.toBeInTheDocument();
  await waitFor(() => expect(client.getQueryCache().findAll({ queryKey: ["user", "alice", "project", "project-1"] }).every((query) => query.state.data === undefined)).toBe(true));
});

it("hides parent task content and events after the governance action query loses permission", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => String(url).includes("/tasks?") ? new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })) : String(url).includes("/actions/")
    ? new Response("{}", { status: 403 })
    : new Response(JSON.stringify(governedTask({ action_id: "action-1", content: { goal: "private-task-sentinel" }, events: [{ event_id: "event-private", task_id: "task-1", event_type: "task_started", timestamp: 1234, stage: "private-stage-sentinel" }] })))));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { user_id: "alice", projects: [{ project_id: "project-1", roles: ["developer"] }] });
  useWorkspaceStore.getState().setIdentity("alice", ["project-1"], "project-1");
  render(<QueryClientProvider client={client}><TaskCenter /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("任务 ID"), { target: { value: "task-1" } });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await screen.findByText("当前账号没有执行此操作的权限");
  expect(screen.queryByRole("heading", { name: "private-task-sentinel" })).not.toBeInTheDocument();
  expect(screen.queryByText("private-stage-sentinel")).not.toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "任务结果" })).not.toBeInTheDocument();
});

it("aborts the existing task lookup when leaving the page", async () => {
  let signal: AbortSignal | undefined;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((_url, init) => {
    signal = init.signal;
    return new Promise<Response>(() => undefined);
  }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { user_id: "alice", projects: [{ project_id: "project-1", roles: ["developer"] }] });
  useWorkspaceStore.getState().setIdentity("alice", ["project-1"], "project-1");
  const view = render(<QueryClientProvider client={client}><TaskCenter /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("任务 ID"), { target: { value: "task-1" } });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await waitFor(() => expect(signal).toBeDefined());
  view.unmount();
  expect(signal?.aborted).toBe(true);
});
