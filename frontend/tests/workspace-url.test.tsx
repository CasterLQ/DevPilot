import { StrictMode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, cleanup, waitFor, act, fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { hydrateRoot } from "react-dom/client";
import { useWorkspaceStore, scopedQueryKey } from "@/stores/workspace-store";
import { WorkspaceView } from "@/features/workspace/workspace-view";

const urlState = vi.hoisted(() => ({ query: "project=p1&task=t1" }));
const identityState = vi.hoisted(() => ({ pending: false }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(urlState.query),
  usePathname: () => "/workspace",
}));
vi.mock("@/hooks/use-identity", () => ({
  useIdentity: () => ({
    isPending: identityState.pending,
    isError: false,
    data: {
      tenant_id: "local",
      user_id: "alice",
      projects: [{ project_id: "p1", role: "ADMIN" }],
      capabilities: {
        analysis: true,
        knowledge: true,
        memory: true,
        mcp_readonly: true,
        governance_backend: true,
        governance: true,
        github_writer: true,
      },
    },
  }),
}));

afterEach(() => {
  cleanup();
  useWorkspaceStore.getState().reset();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  urlState.query = "project=p1&task=t1";
  identityState.pending = false;
});

const controlTask = (id = "t1", session = "s1", withReport = true) => ({
  task_id: id,
  execution_id: `exec-${id}`,
  project_id: "p1",
  session_id: session,
  attempt_no: 1,
  generation: 1,
  lifecycle: "SUCCEEDED",
  outcome: "completed",
  task_completed: true,
  event_coverage: "complete",
  report_ref: withReport ? { artifact_id: `art-${id}` } : null,
});

const taskListItem = (id = "t1", session = "s1", goal = "已保存的提问") => ({
  task_id: id,
  execution_id: `exec-${id}`,
  session_id: session,
  goal,
  lifecycle: "SUCCEEDED",
  outcome: "completed",
  task_completed: true,
  attempt_no: 1,
  generation: 1,
  created_at: "2026-11-17T00:00:00Z",
  updated_at: "2026-11-17T00:01:00Z",
});

const taskReport = (id = "t1", message = "服务器持久化报告") => ({
  task_id: id,
  project_id: "p1",
  execution_id: `exec-${id}`,
  message,
});

const emptyConversations = () => Response.json({ items: [], total: 0, limit: 8, offset: 0 });
const emptySse = () => new Response("", { headers: { "Content-Type": "text/event-stream" } });

function renderWorkspace(client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  const view = render(<QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>);
  return { client, view };
}

it("restores a task URL under React StrictMode without losing the read on effect replay", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (url.endsWith("/report")) return Response.json(taskReport());
    if (url.endsWith("/stream")) return emptySse();
    return Response.json(controlTask());
  }));
  render(<StrictMode><QueryClientProvider client={new QueryClient()}><WorkspaceView /></QueryClientProvider></StrictMode>);
  expect(await screen.findByText("服务器持久化报告")).toBeInTheDocument();
});

it("hydrates consistently when client identity is already cached but the server rendered a pending identity", async () => {
  urlState.query = "project=p1";
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(emptyConversations()));
  const client = new QueryClient();
  const tree = () => <QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>;
  identityState.pending = true;
  const container = document.createElement("div");
  container.innerHTML = renderToString(tree());
  document.body.appendChild(container);
  identityState.pending = false;
  const errors = vi.fn();
  let root!: ReturnType<typeof hydrateRoot>;
  await act(async () => { root = hydrateRoot(container, tree(), { onRecoverableError: errors }); });
  expect(errors).not.toHaveBeenCalled();
  await act(async () => root.unmount());
  container.remove();
});

it("clears the selected task when browser navigation removes task from the URL", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (url.endsWith("/report")) return Response.json(taskReport());
    if (url.endsWith("/stream")) return emptySse();
    return Response.json(controlTask());
  }));
  const client = new QueryClient();
  const tree = () => <QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>;
  const rendered = render(tree());
  expect(await screen.findByText("服务器持久化报告")).toBeInTheDocument();
  urlState.query = "project=p1";
  rendered.rerender(tree());
  await waitFor(() => expect(screen.queryByText("服务器持久化报告")).not.toBeInTheDocument());
  expect(screen.getByTestId("active-task-id")).toHaveTextContent("尚未提交");
});

it("hides cached historical reports if session detail refetch is denied", async () => {
  urlState.query = "project=p1&session=s1";
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (denied) return Response.json({}, { status: 403 });
    if (url.includes("/v1/tasks?")) return Response.json({ items: [taskListItem("t1", "s1", "private prompt")], total: 1, limit: 20, offset: 0 });
    if (url.endsWith("/report")) return Response.json(taskReport("t1", "private historical report"));
    if (url.endsWith("/stream")) return emptySse();
    return Response.json(controlTask());
  }));
  const { client } = renderWorkspace();
  expect(await screen.findByText("private historical report")).toBeInTheDocument();
  denied = true;
  await act(async () => { await client.invalidateQueries({ queryKey: scopedQueryKey("alice", "p1", "session", "s1") }); });
  await waitFor(() => expect(screen.queryByText("private historical report")).not.toBeInTheDocument());
  expect(screen.queryByText("private prompt")).not.toBeInTheDocument();
});

it("adds the authoritative session to a task-only URL without adding a history entry", async () => {
  const replace = vi.spyOn(window.history, "replaceState");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (url.endsWith("/report")) return Response.json(taskReport("t1", "持久会话结果"));
    if (url.endsWith("/stream")) return emptySse();
    return Response.json(controlTask());
  }));
  renderWorkspace();
  expect(await screen.findByText("持久会话结果")).toBeInTheDocument();
  await waitFor(() => expect(replace).toHaveBeenCalledWith(null, "", "/workspace?project=p1&task=t1&session=s1"));
});

it("continues the validated session-only URL using its server session ID", async () => {
  urlState.query = "project=p1&session=s1";
  let submitted: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
    if (url === "/api/session/csrf") return Response.json({ token: "csrf-1", header_name: "X-CSRF-TOKEN" });
    if (init?.method === "POST" && url === "/api/proxy/v1/tasks") {
      submitted = JSON.parse(String(init.body));
      return Response.json(controlTask("t2", "s1", false), { status: 202 });
    }
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (url.includes("/v1/tasks?")) return Response.json({ items: [taskListItem("t1", "s1")], total: 1, limit: 20, offset: 0 });
    if (url.endsWith("/report")) return Response.json(taskReport("t1", "持久会话结果"));
    if (url.endsWith("/stream")) return emptySse();
    if (url.includes("/v1/tasks/t2")) return Response.json(controlTask("t2", "s1", false));
    return Response.json(controlTask("t1", "s1"));
  }));
  renderWorkspace();
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("研发任务内容"), { target: { value: "继续本会话" } });
  fireEvent.click(screen.getByRole("button", { name: "提交任务" }));
  await waitFor(() => expect(submitted?.session_id).toBe("s1"));
});

it("disables submission while the URL session is still unverified", async () => {
  urlState.query = "project=p1&session=s1";
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) =>
    url.includes("/v1/conversations?") ? Promise.resolve(emptyConversations()) : new Promise(() => {})));
  renderWorkspace();
  expect(screen.getByLabelText("研发任务内容")).toBeDisabled();
});

it("hides a task that disagrees with the URL session and blocks continuation", async () => {
  urlState.query = "project=p1&session=s1&task=t2";
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (url.includes("/v1/tasks?")) return Response.json({ items: [taskListItem("t1", "s1")], total: 1, limit: 20, offset: 0 });
    if (url.includes("/v1/tasks/t2/report")) return Response.json(taskReport("t2", "另一会话私有结果"));
    if (url.includes("/v1/tasks/t1/report")) return Response.json(taskReport("t1", "持久会话结果"));
    if (url.endsWith("/stream")) return emptySse();
    if (url.includes("/v1/tasks/t2")) return Response.json(controlTask("t2", "s2"));
    return Response.json(controlTask("t1", "s1"));
  }));
  renderWorkspace();
  expect(await screen.findByText(/任务与会话不匹配/)).toBeInTheDocument();
  expect(screen.queryByText("另一会话私有结果")).not.toBeInTheDocument();
  expect(screen.getByLabelText("研发任务内容")).toBeDisabled();
});

it("rechecks cached history when a task refresh loses access", async () => {
  urlState.query = "project=p1&session=s1&task=t1";
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (denied) return Response.json({}, { status: 403 });
    if (url.includes("/v1/conversations?")) {
      return Response.json({
        items: [{ session_id: "s1", title: "private cached title", created_at: "2026-11-17T00:00:00Z", task_count: 1, last_task_at: "2026-11-17T00:01:00Z" }],
        total: 1,
        limit: 8,
        offset: 0,
      });
    }
    if (url.includes("/v1/tasks?")) return Response.json({ items: [taskListItem("t1", "s1")], total: 1, limit: 20, offset: 0 });
    if (url.endsWith("/report")) return Response.json(taskReport("t1", "持久会话结果"));
    if (url.endsWith("/stream")) return emptySse();
    return Response.json(controlTask("t1", "s1"));
  }));
  renderWorkspace();
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  expect(await screen.findByText("private cached title")).toBeInTheDocument();
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "恢复事件流 / 刷新状态" }));
  await waitFor(() => expect(screen.queryByText("已保存的提问")).not.toBeInTheDocument());
  await waitFor(() => expect(screen.queryByText("private cached title")).not.toBeInTheDocument());
});

it("aborts a pending submission when navigation changes only the session before task ID arrives", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  urlState.query = "project=p1&session=s1";
  let resolvePost!: (response: Response) => void;
  let postSignal: AbortSignal | undefined;
  const navigation = vi.spyOn(window.history, "pushState");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
    if (url === "/api/session/csrf") return Response.json({ token: "csrf-1", header_name: "X-CSRF-TOKEN" });
    if (init?.method === "POST" && url === "/api/proxy/v1/tasks") {
      postSignal = init.signal as AbortSignal;
      return new Promise<Response>((resolve) => { resolvePost = resolve; });
    }
    if (url.includes("/v1/conversations?")) return emptyConversations();
    if (url.includes("/v1/tasks?")) return Response.json({ items: [taskListItem("t1", "s1")], total: 1, limit: 20, offset: 0 });
    if (url.endsWith("/report")) return Response.json(taskReport("t1", "持久会话结果"));
    if (url.endsWith("/stream")) return emptySse();
    return Response.json(controlTask("t1", "s1"));
  }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = () => <QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>;
  const view = render(tree());
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "新会话" }));
  urlState.query = "project=p1";
  view.rerender(tree());
  fireEvent.change(screen.getByLabelText("研发任务内容"), { target: { value: "a new session task" } });
  fireEvent.click(screen.getByRole("button", { name: "提交任务" }));
  await waitFor(() => expect(postSignal).toBeDefined());
  urlState.query = "project=p1&session=s1";
  view.rerender(tree());
  expect(postSignal?.aborted).toBe(true);
  await act(async () => { resolvePost(Response.json(controlTask("late-task", "s2", false), { status: 202 })); });
  expect(navigation.mock.calls.some((call) => String(call[2]).includes("late-task"))).toBe(false);
  expect(screen.getByText("已保存的提问")).toBeInTheDocument();
});
