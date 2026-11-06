import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DashboardView } from "@/features/dashboard/dashboard-view";
import { useWorkspaceStore } from "@/stores/workspace-store";

vi.mock("next/navigation", () => ({ usePathname: () => "/dashboard" }));
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });
function mount(roles: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { user_id: "alice", projects: [{ project_id: "p1", roles }] });
  useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1");
  render(<QueryClientProvider client={client}><DashboardView /></QueryClientProvider>);
}
it("renders pending approvals for an approver without querying private task totals", async () => {
  const fetcher = vi.fn().mockResolvedValue(new Response(JSON.stringify({ approvals: [], total: 3, limit: 1, offset: 0 })));
  vi.stubGlobal("fetch", fetcher); mount(["approver"]);
  await waitFor(() => expect(screen.getByTestId("dashboard-pending")).toHaveTextContent("3"));
  expect(screen.getByTestId("dashboard-total")).toHaveTextContent("无读取权限");
  expect(fetcher.mock.calls.every(([url]) => String(url).includes("/approvals?"))).toBe(true);
});
it("clears snapshot counts after a denied refresh", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => {
    if (denied) return new Response("{}", { status: 403 });
    const query = new URL(url, "http://app.test").searchParams;
    return new Response(JSON.stringify(String(url).includes("/approvals?") ? { approvals: [], total: 3, limit: 1, offset: 0 } : { items: [], total: 9, limit: Number(query.get("limit")), offset: 0 }));
  }));
  mount(["developer"]);
  await waitFor(() => expect(screen.getByTestId("dashboard-total")).toHaveTextContent("9"));
  denied = true; fireEvent.click(screen.getByRole("button", { name: "刷新总览" }));
  await screen.findByRole("button", { name: "重新检查权限" });
  expect(screen.queryByTestId("dashboard-total")).not.toBeInTheDocument();
});
