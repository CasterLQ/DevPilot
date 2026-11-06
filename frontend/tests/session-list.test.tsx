import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, act, cleanup } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { SessionList } from "@/features/workspace/session-list";
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("removes private history titles after a 403 refetch", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(() => Promise.resolve(denied ? new Response("{}", { status: 403 }) : new Response(JSON.stringify({ items: [{ session_id: "s1", project_id: "p1", title: "private history title", updated_at: 2, task_count: 1, last_task_id: "t1" }], total: 1, limit: 20, offset: 0 })))));
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><SessionList userId="alice" projectId="p1" busy={false} onNew={vi.fn()} onRestore={vi.fn()} onSelect={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByText("private history title")).toBeInTheDocument();
  denied = true;
  await act(async () => { await client.invalidateQueries(); });
  await waitFor(() => expect(screen.queryByText("private history title")).not.toBeInTheDocument());
});
