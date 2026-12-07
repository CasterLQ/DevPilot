import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { BasicInsights } from "@/features/insights/basic-insights";
import { ObservabilityView } from "@/features/observability/observability-view";
import { ModuleBoundary } from "@/components/module-boundary";
import { useWorkspaceStore } from "@/stores/workspace-store";

const navState = vi.hoisted(() => ({ pathname: "/observability", search: "" }));
vi.mock("next/navigation", () => ({
  usePathname: () => navState.pathname,
  useRouter: () => ({ replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(navState.search),
}));

afterEach(() => {
  cleanup();
  useWorkspaceStore.getState().reset();
  navState.pathname = "/observability";
  navState.search = "";
  vi.unstubAllGlobals();
});

const insightsPayload = (overrides: Record<string, unknown> = {}) => ({
  totals: { tasks: 9, completed: 6, failed: 1 },
  duration_basis: "task_wall_time_including_queue",
  duration: { measured_tasks: 7, average_task_wall_ms: 3200 },
  usage: {
    reported_requests: 0,
    missing_requests: 4,
    input_tokens: null,
    output_tokens: null,
    status: "unavailable",
  },
  ...overrides,
});

function mountWithIdentity(role: "ADMIN" | "ANALYST" | "READER", node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], {
    tenant_id: "local",
    user_id: "alice",
    projects: [{ project_id: "p1", role }, { project_id: "p2", role }],
    capabilities: { analysis: true, knowledge: true, memory: true, mcp_readonly: true, governance_backend: true, governance: false, github_writer: false },
  });
  useWorkspaceStore.getState().setIdentity("alice", ["p1", "p2"], "p1", "local");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, view };
}

it("renders v1 insights totals and distinguishes missing token usage from zero", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(insightsPayload())));
  mountWithIdentity("ANALYST", <ObservabilityView />);
  expect(await screen.findByTestId("basic-task-total")).toHaveTextContent("9");
  expect(screen.getByTestId("basic-input-tokens")).toHaveTextContent("未采集");
  expect(screen.getByText(/已报告 0 个请求，缺失 4 个请求/)).toBeInTheDocument();
});

it("displays reported zero token usage distinctly from unavailable usage", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => Response.json(insightsPayload({
    usage: { reported_requests: 1, missing_requests: 0, input_tokens: 0, output_tokens: 0, status: "reported" },
  }))));
  mountWithIdentity("READER", <BasicInsights userId="alice" projectId="p1" />);
  expect(await screen.findByTestId("basic-input-tokens")).toHaveTextContent(/^0$/);
  expect(screen.getByText(/用量已采集/)).toBeInTheDocument();
});

it("clears cached metrics when refresh loses access", async () => {
  let denied = false;
  vi.stubGlobal("fetch", vi.fn(async () => denied ? Response.json({}, { status: 403 }) : Response.json(insightsPayload())));
  mountWithIdentity("ANALYST", <BasicInsights userId="alice" projectId="p1" />);
  expect(await screen.findByTestId("basic-task-total")).toHaveTextContent("9");
  denied = true;
  fireEvent.click(screen.getByRole("button", { name: "刷新统计" }));
  await waitFor(() => expect(screen.queryByTestId("basic-task-total")).not.toBeInTheDocument());
  expect(screen.getByRole("alert")).toBeInTheDocument();
});

it("switches projects cleanly on the dashboard overview without leaking stale stats", async () => {
  navState.pathname = "/dashboard";
  vi.stubGlobal("fetch", vi.fn(async (url: string) => Response.json(
    url.includes("project_id=p2") ? insightsPayload({ totals: { tasks: 4, completed: 2, failed: 0 } }) : insightsPayload(),
  )));
  mountWithIdentity("ADMIN", <ModuleBoundary><div>child</div></ModuleBoundary>);
  expect(await screen.findByTestId("basic-task-total")).toHaveTextContent("9");
  act(() => {
    fireEvent.change(screen.getByLabelText("授权项目"), { target: { value: "p2" } });
  });
  expect(await screen.findByTestId("basic-task-total")).toHaveTextContent("4");
});
