import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TaskCenter } from "@/features/tasks/task-center";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";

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

afterEach(() => {
  cleanup();
  useWorkspaceStore.getState().reset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const controlSummary = (fields: Record<string, unknown> = {}) => ({
  task_id: "task-1",
  execution_id: "exec-1",
  session_id: "session-1",
  goal: "private-list-sentinel",
  lifecycle: "SUCCEEDED",
  outcome: "completed",
  task_completed: true,
  attempt_no: 1,
  generation: 1,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:01:00Z",
  ...fields,
});

function mount(role: "ADMIN" | "ANALYST" | "READER" = "ANALYST") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], {
    tenant_id: "local",
    user_id: "alice",
    projects: [{ project_id: "project-1", role }, { project_id: "project-2", role: "READER" }],
    capabilities: { analysis: true, knowledge: true, memory: true, mcp_readonly: true, governance_backend: true, governance: false, github_writer: false },
  });
  useWorkspaceStore.getState().setIdentity("alice", ["project-1", "project-2"], "project-1", "local");
  const view = render(<QueryClientProvider client={client}><TaskCenter /></QueryClientProvider>);
  return { client, view };
}

it("filters by control lifecycle and syncs URL pagination across pages", async () => {
  const fetcher = vi.fn().mockImplementation(async (url: string) => {
    const params = new URL(url, "http://app.test").searchParams;
    const offset = Number(params.get("offset") ?? 0);
    return Response.json({
      items: offset === 0 ? [controlSummary()] : [],
      total: 21,
      limit: 20,
      offset,
    });
  });
  vi.stubGlobal("fetch", fetcher);
  mount();
  await screen.findByText("private-list-sentinel");
  fireEvent.change(screen.getByLabelText("任务状态"), { target: { value: "SUCCEEDED" } });
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes("lifecycle=SUCCEEDED"))).toBe(true));
  expect(new URLSearchParams(window.location.search).get("lifecycle")).toBe("SUCCEEDED");
  fireEvent.click(await screen.findByRole("button", { name: "下一页" }));
  await waitFor(() => expect(new URLSearchParams(window.location.search).get("offset")).toBe("20"));
  expect(await screen.findByRole("button", { name: "上一页" })).toBeEnabled();
});

it("clears cached task list and shows denial alert when next page loses access", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => {
    if (denied) return Response.json({}, { status: 403 });
    return Response.json({ items: [controlSummary()], total: 21, limit: 20, offset: 0 });
  }));
  const { client } = mount();
  await screen.findByText("private-list-sentinel");
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await screen.findByRole("alert");
  expect(screen.queryByText("private-list-sentinel")).not.toBeInTheDocument();
  await waitFor(() => expect(
    client.getQueryCache().findAll({ queryKey: scopedQueryKey("alice", "project-1") }).every((query) => query.state.data === undefined),
  ).toBe(true));
});

it("looks up a task directly by ID and renders its persisted report", async () => {
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (url.includes("/v1/tasks?")) return Response.json({ items: [], total: 0, limit: 20, offset: 0 });
    if (url.endsWith("/report")) return Response.json({ task_id: "task-1", project_id: "project-1", execution_id: "exec-1", goal: "直接查询的任务目标" });
    return Response.json({
      task_id: "task-1",
      execution_id: "exec-1",
      project_id: "project-1",
      session_id: "session-1",
      attempt_no: 1,
      generation: 1,
      lifecycle: "SUCCEEDED",
      outcome: "completed",
      task_completed: true,
      report_ref: { artifact_id: "art-1" },
    });
  }));
  mount();
  fireEvent.change(screen.getByLabelText("任务 ID"), { target: { value: "task-1" } });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  expect(await screen.findByRole("heading", { name: "直接查询的任务目标" })).toBeInTheDocument();
});

it("aborts an in-flight direct task lookup when leaving the page", async () => {
  let signal: AbortSignal | undefined;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    if (url.includes("/v1/tasks?")) return Promise.resolve(Response.json({ items: [], total: 0, limit: 20, offset: 0 }));
    signal = init?.signal ?? undefined;
    return new Promise<Response>(() => undefined);
  }));
  const { view } = mount();
  fireEvent.change(screen.getByLabelText("任务 ID"), { target: { value: "task-1" } });
  fireEvent.click(screen.getByRole("button", { name: "查询" }));
  await waitFor(() => expect(signal).toBeDefined());
  view.unmount();
  expect(signal?.aborted).toBe(true);
});
