import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, act, cleanup, fireEvent } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SessionList } from "@/features/workspace/session-list";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });

it("shows compact selected sessions and requests eight conversations per page", async () => {
  const sessionId = "session-933e1844-86bc-4c28-a2ab-99c9adcd1bfb";
  const fetcher = vi.fn(async (url: string) => Response.json({ items: [{ session_id: sessionId, title: sessionId, created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 3 }], total: 16, limit: 8, offset: new URL(url, "http://localhost").searchParams.get("offset") === "8" ? 8 : 0 }));
  vi.stubGlobal("fetch", fetcher);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onSelect = vi.fn();
  render(<QueryClientProvider client={client}><SessionList userId="alice" projectId="p1" activeSessionId={sessionId} busy={false} onNew={vi.fn()} onRestore={vi.fn()} onSelect={onSelect} /></QueryClientProvider>);
  const session = await screen.findByRole("button", { name: /会话 933e1844/ });
  expect(session).toHaveAttribute("title", sessionId);
  expect(session).toHaveAttribute("aria-current", "true");
  expect(screen.getByText("第 1 / 2 页")).toBeInTheDocument();
  expect(fetcher.mock.calls[0][0]).toContain("limit=8");
  fireEvent.click(session);
  expect(onSelect).toHaveBeenCalledWith(sessionId, "");
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  await waitFor(() => expect(fetcher.mock.calls.some(([url]) => String(url).includes("offset=8"))).toBe(true));
});

it("removes private history titles after a 403 refetch", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(denied ? new Response("{}", { status: 403 }) : new Response(JSON.stringify({ items: [{ session_id: "private-history-title", title: "private-history-title", created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 1 }], total: 1, limit: 20, offset: 0 })))));
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><SessionList userId="alice" projectId="p1" busy={false} onNew={vi.fn()} onRestore={vi.fn()} onSelect={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByText("private-history-title")).toBeInTheDocument();
  denied = true;
  await act(async () => { await client.invalidateQueries(); });
  await waitFor(() => expect(screen.queryByText("private-history-title")).not.toBeInTheDocument());
});

it("deletes only after confirmation and clears the selected conversation cache", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  let deleted = false;
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/session/csrf") return Response.json({ token: "csrf", header_name: "X-CSRF-TOKEN" });
    if (init?.method === "DELETE") {
      expect(new Headers(init.headers).get("X-CSRF-TOKEN")).toBe("csrf");
      deleted = true;
      return Response.json({ deleted: true, project_id: "p1", session_id: "session-one" });
    }
    return Response.json({ items: deleted ? [] : [{ session_id: "session-one", title: "session-one", created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 2 }], total: deleted ? 0 : 1, limit: 20, offset: 0 });
  });
  vi.stubGlobal("fetch", fetcher);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const cacheKey = scopedQueryKey("alice", "p1", "session", "session-one");
  client.setQueryData(cacheKey, { private: "conversation content" });
  const onDeleted = vi.fn();
  render(<QueryClientProvider client={client}><SessionList userId="alice" projectId="p1" busy={false} onNew={vi.fn()} onRestore={vi.fn()} onSelect={vi.fn()} onDeleted={onDeleted} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "删除会话 session-one" }));
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "DELETE")).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await screen.findByText("当前项目没有会话。");
  expect(client.getQueryData(cacheKey)).toBeUndefined();
  expect(onDeleted).toHaveBeenCalledWith("session-one");
  const calls = fetcher.mock.calls.filter(([, init]) => init?.method === "DELETE");
  expect(calls).toHaveLength(1);
  expect(calls[0][0]).toBe("/api/proxy/v1/conversations/session-one?project_id=p1");
});

it("keeps the conversation visible after a failed deletion and allows an explicit retry", async () => {
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1", "local");
  const fetcher = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/session/csrf") return Response.json({ token: "csrf", header_name: "X-CSRF-TOKEN" });
    if (init?.method === "DELETE") return Response.json({}, { status: 503 });
    return Response.json({ items: [{ session_id: "session-one", title: "session-one", created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 1 }], total: 1, limit: 20, offset: 0 });
  });
  vi.stubGlobal("fetch", fetcher);
  const onDeleted = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><SessionList userId="alice" projectId="p1" busy={false} onNew={vi.fn()} onRestore={vi.fn()} onSelect={vi.fn()} onDeleted={onDeleted} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "删除会话 session-one" }));
  fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await screen.findByRole("alert");
  expect(onDeleted).not.toHaveBeenCalled();
  expect(fetcher.mock.calls.filter(([, init]) => init?.method === "DELETE")).toHaveLength(1);
  await waitFor(() => expect(screen.getByRole("button", { name: "确认删除" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "确认删除" }));
  await waitFor(() => expect(fetcher.mock.calls.filter(([, init]) => init?.method === "DELETE")).toHaveLength(2));
});
