import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DashboardView } from "@/features/dashboard/dashboard-view";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { dashboardFixture, summaryFixture, bucketFixture } from "./fixtures/insights";
import { AggregateMetrics } from "@/features/observability/aggregate-metrics";
import { ObservabilitySummarySchema } from "@/types/insights";
import { ObservabilityView } from "@/features/observability/observability-view";
import { AppShell } from "@/components/app-shell";

vi.mock("next/navigation", () => ({ usePathname: () => "/dashboard", useRouter: () => ({ replace: vi.fn() }), useSearchParams: () => new URLSearchParams(window.location.search) }));
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); window.history.replaceState(null, "", "/"); vi.unstubAllGlobals(); });
function mount(roles: string[], mode = "dashboard") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { user_id: "alice", projects: [{ project_id: "p1", roles }, { project_id: "p2", roles }] });
  useWorkspaceStore.getState().setIdentity("alice", ["p1", "p2"], "p1");
  const content = () => <QueryClientProvider client={client}>{mode === "observation" ? <ObservabilityView /> : mode === "shell" ? <AppShell><DashboardView /></AppShell> : <DashboardView />}</QueryClientProvider>;
  const view = render(content());
  return { client, redraw: () => view.rerender(content()) };
}
it("renders pending approvals for an approver without querying private task totals", async () => {
  const fetcher = vi.fn().mockImplementation(async (url) => new Response(JSON.stringify({ ...dashboardFixture(url), task_counts: null, recent_tasks: null, pending_approvals: { count: 3, state: "pending", scope: "project", time_basis: "current_all_time" } })));
  vi.stubGlobal("fetch", fetcher); mount(["approver"]);
  await waitFor(() => expect(screen.getByTestId("dashboard-pending")).toHaveTextContent("3"));
  expect(screen.getByTestId("dashboard-total")).toHaveTextContent("无读取权限");
  expect(fetcher.mock.calls.every(([url]) => String(url).includes("/dashboard?"))).toBe(true);
  expect(screen.getByText("项目可见范围 · 全时段 pending")).toBeInTheDocument();
});
it("clears snapshot counts after a denied refresh", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => {
    if (denied) return new Response("{}", { status: 403 });
    return new Response(JSON.stringify(dashboardFixture(url)));
  }));
  mount(["developer"]);
  await waitFor(() => expect(screen.getByTestId("dashboard-total")).toHaveTextContent("9"));
  denied = true; fireEvent.click(screen.getByRole("button", { name: "刷新总览" }));
  await screen.findByRole("button", { name: "重新检查权限" });
  expect(screen.queryByTestId("dashboard-total")).not.toBeInTheDocument();
});
it("aborts an old snapshot on project change and discards its late response", async () => {
  let finish!: (value: Response) => void;
  let oldSignal: AbortSignal | undefined;
  let refresh = false;
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url, init) => {
    const snapshot = dashboardFixture(url);
    if (snapshot.project_id === "p1" && refresh) { oldSignal = init.signal; return new Promise<Response>((resolve) => { finish = resolve; }); }
    if (snapshot.project_id === "p2") snapshot.task_counts.total = 4;
    return new Response(JSON.stringify(snapshot));
  }));
  mount(["developer"]);
  await waitFor(() => expect(screen.getByTestId("dashboard-total")).toHaveTextContent("9"));
  refresh = true; fireEvent.click(screen.getByRole("button", { name: "刷新总览" }));
  await waitFor(() => expect(oldSignal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("p2"));
  await waitFor(() => expect(screen.getByTestId("dashboard-total")).toHaveTextContent("4"));
  expect(oldSignal?.aborted).toBe(true);
  await act(async () => finish(new Response(JSON.stringify(dashboardFixture()))));
  expect(screen.getByTestId("dashboard-total")).toHaveTextContent("4");
});
it("shows reported zero and missing coverage separately in summary and UTC trend detail", () => {
  const summary = summaryFixture();
  summary.usage = { ...summary.usage, reported_total_tokens: 0, sample_count: 1, eligible_count: 2 };
  summary.trend.buckets = [bucketFixture(0, 3600), bucketFixture(3600, 3700)];
  summary.trend.buckets[1].usage = { ...summary.usage };
  render(<AggregateMetrics summary={ObservabilitySummarySchema.parse(summary)} />);
  expect(screen.getByTestId("summary-tokens")).toHaveTextContent(/^0$/);
  expect(screen.getByText("1/2 条角色终态上报")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("趋势指标"), { target: { value: "tokens" } });
  expect(screen.getByRole("img", { name: /UTC/ }).querySelectorAll("[data-missing=true]")).toHaveLength(1);
  fireEvent.click(screen.getByText("查看趋势明细"));
  expect(screen.getByRole("cell", { name: "1970-01-01 01:01:40 UTC" })).toBeInTheDocument();
});
it("keeps the dashboard URL synchronized when the shell switches projects", async () => {
  window.history.replaceState(null, "", "/dashboard?project=p1&range=0");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => { const data = dashboardFixture(url); if (data.project_id === "p2") data.task_counts.total = 4; return new Response(JSON.stringify(data)); }));
  mount(["developer"], "shell");
  await waitFor(() => expect(screen.getByTestId("dashboard-total")).toHaveTextContent("9"));
  fireEvent.change(screen.getByLabelText("授权项目"), { target: { value: "p2" } });
  await waitFor(() => expect(screen.getByTestId("dashboard-total")).toHaveTextContent("4"));
  expect(new URLSearchParams(window.location.search).get("project")).toBe("p2");
});
it("does not reuse the unfiltered summary cache for the literal workflow id all", async () => {
  window.history.replaceState(null, "", "/observability?project=p1&range=0");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async (url) => {
    if (String(url).includes("/tasks?")) return new Response(JSON.stringify({ items: [], total: 0, limit: 20, offset: 0 }));
    const data = summaryFixture(url); data.coverage.task_count = data.workflow_id === null ? 9 : 0;
    return new Response(JSON.stringify(data));
  }));
  const view = mount(["viewer"], "observation");
  await waitFor(() => expect(screen.getByTestId("summary-tasks")).toHaveTextContent("9"));
  window.history.replaceState(null, "", "/observability?project=p1&range=0&workflow_id=all");
  view.redraw();
  await waitFor(() => expect(screen.getByTestId("summary-tasks")).toHaveTextContent("0"));
});
