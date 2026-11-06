import { StrictMode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, cleanup, waitFor, act, fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { WorkspaceView } from "@/features/workspace/workspace-view";
import { renderToString } from "react-dom/server";
import { hydrateRoot } from "react-dom/client";
import { sourceTask } from "./fixtures/proposal";

const urlState = vi.hoisted(() => ({ query: "project=p1&task=t1" }));
const identityState = vi.hoisted(() => ({ pending: false }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(urlState.query) }));
vi.mock("@/hooks/use-identity", () => ({ useIdentity: () => ({ isPending: identityState.pending, isError: false, data: { user_id: "alice", projects: [{ project_id: "p1", roles: ["developer"] }] } }) }));
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); vi.restoreAllMocks(); urlState.query = "project=p1&task=t1"; identityState.pending = false; });

it("clears the source report, Inspector and history when proposal lookup discovers project revocation", async () => {
  urlState.query = "project=p1&task=t1&session=s1";
  let denied = false;
  const source = sourceTask({ task_id: "t1", run_id: "r1", session_id: "s1", project_id: "p1" });
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url: string) => {
    if (denied) return new Response("{}", { status: 404 });
    if (url.includes("/sessions?")) return new Response(JSON.stringify({ items: [{ session_id: "s1", project_id: "p1", title: "private source history", updated_at: 1, task_count: 1, last_task_id: "t1" }], total: 1, limit: 20, offset: 0 }));
    if (url.includes("/sessions/")) return new Response(JSON.stringify({ session_id: "s1", project_id: "p1", items: [{ task: source, user_message: "private source question" }], total: 1, limit: 20, offset: 0 }));
    return new Response(JSON.stringify(source));
  }));
  renderWorkspace();
  expect(await screen.findByRole("button", { name: "创建治理提案" })).toBeInTheDocument();
  expect(await screen.findByText("private source history")).toBeInTheDocument();
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "创建治理提案" }));
  await waitFor(() => expect(screen.queryByText("private source question")).not.toBeInTheDocument());
  await waitFor(() => expect(screen.queryByText("private source history")).not.toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "创建治理提案" })).not.toBeInTheDocument();
  expect(screen.getByTestId("active-task-id")).toHaveTextContent("尚未提交");
});

it("restores a task URL under React StrictMode without losing the read on effect replay", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve(url.includes("/sessions?") ? new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })) : new Response(JSON.stringify({ task_id: "t1", run_id: "r1", session_id: "s1", project_id: "p1", lifecycle: "completed", status: "COMPLETED", is_terminal: true, task_completed: true, outcome: "completed", content: { message: "服务器持久化报告" }, events: [] })))));
  render(<StrictMode><QueryClientProvider client={new QueryClient()}><WorkspaceView /></QueryClientProvider></StrictMode>);
  expect(await screen.findByText("服务器持久化报告")).toBeInTheDocument();
});

it("hydrates consistently when client identity is already cached but the server rendered a pending identity", async () => {
  urlState.query = "project=p1";
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }))));
  const client = new QueryClient();
  const tree = () => <QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>;
  identityState.pending = true;
  const container = document.createElement("div"); container.innerHTML = renderToString(tree());
  document.body.appendChild(container);
  identityState.pending = false;
  const errors = vi.fn();
  let root!: ReturnType<typeof hydrateRoot>;
  await act(async () => { root = hydrateRoot(container, tree(), { onRecoverableError: errors }); });
  expect(errors).not.toHaveBeenCalled();
  await act(async () => root.unmount()); container.remove();
});

it("clears the selected task when browser navigation removes task from the URL", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve(url.includes("/sessions?") ? new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })) : new Response(JSON.stringify({ task_id: "t1", run_id: "r1", session_id: "s1", project_id: "p1", lifecycle: "completed", status: "COMPLETED", is_terminal: true, task_completed: true, outcome: "completed", content: { message: "服务器持久化报告" }, events: [] })))));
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
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  urlState.query = "project=p1&session=s1";
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve(url.includes("/sessions?") ? new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })) : denied ? new Response("{}", { status: 403 }) : new Response(JSON.stringify({ session_id: "s1", project_id: "p1", total: 1, limit: 20, offset: 0, items: [{ user_message: "private prompt", task: { task_id: "t1", run_id: "r1", session_id: "s1", project_id: "p1", lifecycle: "completed", status: "COMPLETED", task_completed: true, outcome: "completed", content: { message: "private historical report" }, events: [] } }] })))));
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>);
  expect(await screen.findByText("private historical report")).toBeInTheDocument();
  denied = true;
  await act(async () => { await client.invalidateQueries({ queryKey: ["user", "alice", "project", "p1", "session", "s1"] }); });
  await waitFor(() => expect(screen.queryByText("private historical report")).not.toBeInTheDocument());
  expect(screen.queryByText("private prompt")).not.toBeInTheDocument();
});

const persistedTask = (id = "t1", session = "s1") => ({ task_id: id, run_id: id, session_id: session, project_id: "p1", workflow_id: "devpilot-analysis", lifecycle: "completed", status: "COMPLETED", task_completed: true, outcome: "completed", content: { message: "持久会话结果" }, events: [] });
const persistedSession = () => ({ session_id: "s1", project_id: "p1", total: 1, limit: 20, offset: 0, items: [{ user_message: "已保存的提问", task: persistedTask() }] });
function renderWorkspace() {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  return render(<QueryClientProvider client={new QueryClient()}><WorkspaceView /></QueryClientProvider>);
}

it("adds the authoritative session to a task-only URL without adding a history entry", async () => {
  const replace = vi.spyOn(window.history, "replaceState");
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => Promise.resolve(url.includes("/sessions?") ? new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })) : new Response(JSON.stringify(persistedTask())))));
  renderWorkspace();
  expect(await screen.findByText("持久会话结果")).toBeInTheDocument();
  await waitFor(() => expect(replace).toHaveBeenCalledWith(null, "", "/workspace?project=p1&task=t1&session=s1"));
});

it("continues the validated session-only URL using its server session ID", async () => {
  urlState.query = "project=p1&session=s1";
  let submitted: Record<string, unknown> | undefined;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      submitted = JSON.parse(init.body as string);
      return Promise.resolve(new Response("", { headers: { "content-type": "text/event-stream", "x-task-id": "t2" } }));
    }
    if (url.includes("/sessions?")) return Promise.resolve(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })));
    return Promise.resolve(new Response(JSON.stringify(url.includes("/sessions/") ? persistedSession() : persistedTask("t2"))));
  }));
  renderWorkspace();
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("研发任务内容"), { target: { value: "继续本会话" } });
  fireEvent.click(screen.getByRole("button", { name: "提交任务" }));
  await waitFor(() => expect(submitted?.session_id).toBe("s1"));
});

it("disables submission while the URL session is still unverified", async () => {
  urlState.query = "project=p1&session=s1";
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => url.includes("/sessions?") ? Promise.resolve(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }))) : new Promise(() => {})));
  renderWorkspace();
  expect(screen.getByLabelText("研发任务内容")).toBeDisabled();
});

it("hides a task that disagrees with the URL session and blocks continuation", async () => {
  urlState.query = "project=p1&session=s1&task=t2";
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => {
    if (url.includes("/sessions?")) return Promise.resolve(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })));
    return Promise.resolve(new Response(JSON.stringify(url.includes("/sessions/") ? persistedSession() : { ...persistedTask("t2", "s2"), content: { message: "另一会话私有结果" } })));
  }));
  renderWorkspace();
  expect(await screen.findByText(/任务与会话不匹配/)).toBeInTheDocument();
  expect(screen.queryByText("另一会话私有结果")).not.toBeInTheDocument();
  expect(screen.getByLabelText("研发任务内容")).toBeDisabled();
});

it("rechecks cached history when a task refresh loses access", async () => {
  urlState.query = "project=p1&session=s1&task=t1";
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => {
    if (denied) return Promise.resolve(new Response("{}", { status: 403 }));
    if (url.includes("/sessions?")) return Promise.resolve(new Response(JSON.stringify({ items: [{ session_id: "s1", project_id: "p1", title: "private cached title", updated_at: 1, task_count: 1, last_task_id: "t1" }], total: 1, limit: 20, offset: 0 })));
    return Promise.resolve(new Response(JSON.stringify(url.includes("/sessions/") ? persistedSession() : persistedTask())));
  }));
  renderWorkspace();
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  expect(await screen.findByText("private cached title")).toBeInTheDocument();
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "恢复事件流 / 刷新状态" }));
  await waitFor(() => expect(screen.queryByText("已保存的提问")).not.toBeInTheDocument());
  await waitFor(() => expect(screen.queryByText("private cached title")).not.toBeInTheDocument());
});

it.each(["list", "detail"])("clears the other history regions when the %s query first loses access", async (entry) => {
  urlState.query = "project=p1&session=s1&task=t1";
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string) => {
    if (denied) return Promise.resolve(new Response("{}", { status: 403 }));
    if (url.includes("/sessions?")) return Promise.resolve(new Response(JSON.stringify({ items: [{ session_id: "s1", project_id: "p1", title: "private cached title", updated_at: 1, task_count: 1, last_task_id: "t1" }], total: 1, limit: 20, offset: 0 })));
    return Promise.resolve(new Response(JSON.stringify(url.includes("/sessions/") ? persistedSession() : persistedTask())));
  }));
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>);
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  expect(await screen.findByText("private cached title")).toBeInTheDocument();
  denied = true;
  if (entry === "list") {
    fireEvent.change(screen.getByLabelText("搜索历史会话"), { target: { value: "query after revocation" } });
    fireEvent.click(screen.getByRole("button", { name: /^搜索$/ }));
  } else {
    await act(async () => { await client.invalidateQueries({ queryKey: ["user", "alice", "project", "p1", "session", "s1"] }); });
  }
  await waitFor(() => expect(screen.queryByText("已保存的提问")).not.toBeInTheDocument());
  await waitFor(() => expect(screen.queryByText("private cached title")).not.toBeInTheDocument());
  expect(screen.getByLabelText("研发任务内容")).toBeDisabled();
  expect(screen.getByTestId("active-task-id")).toHaveTextContent("尚未提交");
});

it("aborts a pending submission when navigation changes only the session before task ID arrives", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  urlState.query = "project=p1&session=s1";
  let resolvePost!: (response: Response) => void;
  let postSignal: AbortSignal | undefined;
  const navigation = vi.spyOn(window.history, "pushState");
  vi.stubGlobal("fetch", vi.fn().mockImplementation((url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      postSignal = init.signal as AbortSignal;
      return new Promise<Response>((resolve) => { resolvePost = resolve; });
    }
    if (url.includes("/sessions?")) return Promise.resolve(new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 })));
    return Promise.resolve(new Response(JSON.stringify(url.includes("/sessions/") ? persistedSession() : persistedTask("late-task", "s2"))));
  }));
  const client = new QueryClient();
  const tree = () => <QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>;
  const view = render(tree());
  expect(await screen.findByText("已保存的提问")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "＋ 新会话" }));
  urlState.query = "project=p1";
  view.rerender(tree());
  fireEvent.change(screen.getByLabelText("研发任务内容"), { target: { value: "a new session task" } });
  fireEvent.click(screen.getByRole("button", { name: "提交任务" }));
  await waitFor(() => expect(postSignal).toBeDefined());
  urlState.query = "project=p1&session=s1";
  view.rerender(tree());
  expect(postSignal?.aborted).toBe(true);
  await act(async () => { resolvePost(new Response("", { headers: { "content-type": "text/event-stream", "x-task-id": "late-task" } })); });
  expect(navigation.mock.calls.some((call) => String(call[2]).includes("late-task"))).toBe(false);
  expect(screen.getByText("已保存的提问")).toBeInTheDocument();
});
