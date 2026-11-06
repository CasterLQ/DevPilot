import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MemoryCenter } from "@/features/memory/memory-center";
import { KnowledgeCenter } from "@/features/knowledge/knowledge-center";
import { useWorkspaceStore } from "@/stores/workspace-store";

vi.mock("next/navigation", () => ({ usePathname: () => "/memory" }));
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });
const record = { id: "memory-1", kind: "user_preference", scope: "user", key: "output_format", value: "JSON", source_type: "user_explicit", source_ref: "capture-ref", source_quote: "报告使用JSON", version: 1, created_at: 1, updated_at: 1, expires_at: null };
function mount(roles = ["developer"], knowledge = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { user_id: "alice", projects: [{ project_id: "p1", roles }, { project_id: "p2", roles }] });
  useWorkspaceStore.getState().setIdentity("alice", ["p1", "p2"], "p1");
  render(<QueryClientProvider client={client}>{knowledge ? <KnowledgeCenter /> : <MemoryCenter />}</QueryClientProvider>);
  return client;
}
it("clears viewer memory and cache after a denied refresh and provides no write controls", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => new Response(JSON.stringify(denied ? {} : { memories: [record], total: 1, limit: 20, offset: 0 }), { status: denied ? 403 : 200 })));
  const client = mount(["viewer"]);
  await screen.findByText("JSON");
  expect(screen.queryByRole("button", { name: "保存记忆" })).not.toBeInTheDocument();
  denied = true; fireEvent.click(screen.getByRole("button", { name: "刷新记忆" }));
  await screen.findByRole("button", { name: "重新检查权限" });
  expect(screen.queryByText("JSON")).not.toBeInTheDocument();
  expect(client.getQueryCache().findAll({ queryKey: ["user", "alice", "project", "p1"] }).every((query) => query.state.data === undefined)).toBe(true);
});

it("checks durable index state after a timed-out rebuild without retrying the POST", async () => {
  let rebuilt = false;
  const fetcher = vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") { rebuilt = true; return new Response("{}", { status: 504 }); }
    return new Response(JSON.stringify(String(url).includes("/index?")
      ? { project_id: "p1", index_status: rebuilt ? "failed" : "ready", job: null }
      : { documents: [], total: 0, limit: 20, offset: 0, index_status: "ready" }));
  });
  vi.stubGlobal("fetch", fetcher); mount(["developer"], true);
  const rebuild = await screen.findByRole("button", { name: "重建项目索引" });
  await waitFor(() => expect(rebuild).toBeEnabled());
  fireEvent.click(rebuild);
  fireEvent.click(screen.getByRole("button", { name: "确认重建" }));
  await waitFor(() => expect(screen.getByTestId("knowledge-index-state")).toHaveTextContent("failed"));
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
});
it("discards a late search result after switching the knowledge project", async () => {
  let signal: AbortSignal | undefined; let finish!: (value: Response) => void;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") { signal = init.signal; return new Promise<Response>((resolve) => { finish = resolve; }); }
    const project_id = new URL(url, "http://app.test").searchParams.get("project_id");
    return new Response(JSON.stringify(String(url).includes("/index?") ? { project_id, index_status: "ready", job: null } : { documents: [], total: 0, limit: 20, offset: 0, index_status: "ready" }));
  }));
  mount(["viewer"], true);
  fireEvent.change(await screen.findByLabelText("检索问题"), { target: { value: "retry" } });
  fireEvent.click(screen.getByRole("button", { name: "检索测试" }));
  await waitFor(() => expect(signal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("p2"));
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(new Response(JSON.stringify({ project_id: "p1", index_status: "ready", results: [{ source: "private.md", content: "private-sentinel", score: 1, project_id: "p1", content_hash: "hash", evidence_id: "ref" }] }))));
  expect(screen.queryByText("private-sentinel")).not.toBeInTheDocument();
});
it("aborts an in-flight capture on project change and ignores its late result", async () => {
  let signal: AbortSignal | undefined;
  let finish!: (value: Response) => void;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (_url, init) => {
    if (init?.method === "POST") { signal = init.signal; return new Promise<Response>((resolve) => { finish = resolve; }); }
    return new Response(JSON.stringify({ memories: [], total: 0, limit: 20, offset: 0 }));
  }));
  mount();
  fireEvent.change(await screen.findByLabelText("要保存的记忆"), { target: { value: "报告使用 JSON" } });
  fireEvent.click(screen.getByRole("button", { name: "保存记忆" }));
  await waitFor(() => expect(signal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("p2"));
  expect(signal?.aborted).toBe(true);
  await act(async () => finish(new Response(JSON.stringify({ memories: [record] }))));
  expect(screen.queryByText("JSON")).not.toBeInTheDocument();
});

it("keeps prior capture data hidden while permission rechecking is pending", async () => {
  let denied = false; let checking = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (_url, init) => {
    if (init?.method === "POST") return new Response(JSON.stringify({ memories: [record] }));
    if (checking) return new Promise<Response>(() => undefined);
    return new Response(JSON.stringify(denied ? {} : { memories: [record], total: 1, limit: 20, offset: 0 }), { status: denied ? 403 : 200 });
  }));
  mount();
  fireEvent.change(await screen.findByLabelText("要保存的记忆"), { target: { value: "报告使用 JSON" } });
  fireEvent.click(screen.getByRole("button", { name: "保存记忆" }));
  await screen.findByText("output_format · JSON");
  denied = true; fireEvent.click(screen.getByRole("button", { name: "刷新记忆" }));
  const retry = await screen.findByRole("button", { name: "重新检查权限" });
  checking = true; fireEvent.click(retry);
  expect(screen.queryByText("output_format · JSON")).not.toBeInTheDocument();
  expect(screen.queryByLabelText("要保存的记忆")).not.toBeInTheDocument();
});

it("uploads the latest selected file when an earlier file finishes decoding late", async () => {
  let finish!: (bytes: ArrayBuffer) => void;
  const fetcher = vi.fn().mockImplementation(async (url, init) => {
    if (init?.method === "POST") return new Promise<Response>(() => undefined);
    return new Response(JSON.stringify(String(url).includes("/index?") ? { project_id: "p1", index_status: "ready", job: null } : { documents: [], total: 0, limit: 20, offset: 0, index_status: "ready" }));
  });
  vi.stubGlobal("fetch", fetcher); mount(["developer"], true);
  const input = await screen.findByLabelText("上传项目文档");
  fireEvent.change(input, { target: { files: [{ name: "first.md", size: 4, arrayBuffer: () => new Promise<ArrayBuffer>((resolve) => { finish = resolve; }) }] } });
  fireEvent.change(input, { target: { files: [{ name: "latest.md", size: 4, arrayBuffer: async () => new TextEncoder().encode("last").buffer }] } });
  await waitFor(() => expect(screen.getByRole("button", { name: "上传文档" })).toBeEnabled());
  await act(async () => finish(new TextEncoder().encode("first").buffer));
  fireEvent.click(screen.getByRole("button", { name: "上传文档" }));
  await waitFor(() => expect(fetcher.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body).toContain('"filename":"latest.md"'));
});
