import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { McpCenter } from "@/features/mcp/mcp-center";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { mcpCall, mcpCheck, mcpServer } from "./fixtures/mcp";

vi.mock("next/navigation", () => ({ usePathname: () => "/mcp" }));
afterEach(() => {
  cleanup();
  useWorkspaceStore.getState().reset();
  vi.unstubAllGlobals();
});
function mount(role = "ANALYST") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  client.setQueryData(["identity"], {
    tenant_id: "local",
    user_id: "alice",
    capabilities: {
      analysis: true,
      knowledge: true,
      memory: true,
      mcp_readonly: true,
      governance: false,
      github_writer: false,
    },
    projects: [
      { project_id: "project-1", role },
      { project_id: "project-2", role },
    ],
  });
  useWorkspaceStore
    .getState()
    .setIdentity("alice", ["project-1", "project-2"], "project-1");
  const view = render(
    <QueryClientProvider client={client}>
      <McpCenter />
    </QueryClientProvider>,
  );
  return { client, ...view };
}
function fixtureFetch(
  override?: (url: string, init?: RequestInit) => Promise<Response> | undefined,
) {
  const fetcher = vi.fn().mockImplementation(async (input, init) => {
    const url = String(input);
    if (url === "/api/session/csrf")
      return Response.json({ token: "csrf-test", header_name: "X-CSRF-TOKEN" });
    const custom = override?.(url, init);
    if (custom) return await custom;
    const project =
      new URL(url, "http://app.test").searchParams.get("project_id") ??
      "project-1";
    const body = url.includes("/tools?")
      ? mcpCheck
      : url.includes("/check")
        ? mcpCheck
        : url.includes("/calls?")
          ? {
              items: [],
              total: 0,
              limit: 20,
              offset: 0,
              coverage: "m4_terminal_events",
            }
          : { project_id: project, servers: [mcpServer] };
    return new Response(JSON.stringify(body));
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

it("discovers and checks only after explicit clicks, with no rediscovery on focus", async () => {
  const fetcher = fixtureFetch();
  mount();
  expect(await screen.findByText("Project read-only MCP")).toBeInTheDocument();
  expect(
    fetcher.mock.calls.filter(
      ([url]) =>
        String(url).includes("/tools?") || String(url).includes("/check"),
    ),
  ).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "发现工具" }));
  expect(
    await screen.findByText("Read-only read_project_file"),
  ).toBeInTheDocument();
  expect(screen.getAllByText("仓库未配置")).toHaveLength(2);
  fireEvent(window, new Event("focus"));
  fireEvent.click(screen.getByRole("button", { name: "检查连接" }));
  await waitFor(() =>
    expect(
      fetcher.mock.calls.filter(([url]) => String(url).includes("/check")),
    ).toHaveLength(1),
  );
  expect(
    fetcher.mock.calls.filter(([url]) => String(url).includes("/tools?")),
  ).toHaveLength(1);
});

it("shows timeout over HTTP 200 as a failed check and enables an explicit retry", async () => {
  fixtureFetch((url) =>
    url.endsWith("/check")
      ? Promise.resolve(
          new Response(
            JSON.stringify({
              ...mcpCheck,
              status: "timeout",
              error_code: "discovery_timeout",
            }),
          ),
        )
      : undefined,
  );
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "检查连接" }));
  expect(await screen.findByText("连接超时")).toBeInTheDocument();
  expect(screen.getByText("discovery_timeout")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "检查连接" })).toBeEnabled();
});

it("refreshes safe inventory after tools 503 to display the persisted failure", async () => {
  let failed = false;
  fixtureFetch((url) => {
    if (url.includes("/tools?")) {
      failed = true;
      return Promise.resolve(new Response("{}", { status: 503 }));
    }
    if (url.includes("/servers?") && failed)
      return Promise.resolve(
        new Response(
          JSON.stringify({
            project_id: "project-1",
            servers: [
              {
                ...mcpServer,
                last_check: {
                  ...mcpCheck,
                  status: "unavailable",
                  error_code: "discovery_failed",
                },
              },
            ],
          }),
        ),
      );
  });
  mount();
  fireEvent.click(await screen.findByRole("button", { name: "发现工具" }));
  expect(await screen.findByText("连接不可用")).toBeInTheDocument();
  expect(
    screen.queryByText("Read-only read_project_file"),
  ).not.toBeInTheDocument();
});

it("lets viewers discover while withholding the check operation", async () => {
  fixtureFetch();
  mount("READER");
  expect(await screen.findByRole("button", { name: "发现工具" })).toBeEnabled();
  expect(
    screen.queryByRole("button", { name: "检查连接" }),
  ).not.toBeInTheDocument();
});

it("renders terminal history, inference attribution, pagination and task filter", async () => {
  const fetcher = fixtureFetch((url) => {
    if (!url.includes("/calls?")) return;
    const query = new URL(url, "http://app.test").searchParams;
    const offset = Number(query.get("offset"));
    return Promise.resolve(
      new Response(
        JSON.stringify({
          items: offset ? [] : [mcpCall({ attribution: "legacy_tool_name" })],
          total: 21,
          limit: 20,
          offset,
          coverage: "m4_terminal_events",
        }),
      ),
    );
  });
  mount();
  expect(await screen.findByText("来源推断")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "task-1" })).toHaveAttribute(
    "href",
    "/workspace?project=project-1&task=task-1",
  );
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  expect(await screen.findByText("本页没有终态调用记录")).toBeInTheDocument();
  expect(screen.getByText("共 21 条终态调用")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("按任务 ID 筛选"), {
    target: { value: "task-1" },
  });
  fireEvent.click(screen.getByRole("button", { name: "应用筛选" }));
  await waitFor(() => {
    const requests = fetcher.mock.calls.filter(([url]) =>
      String(url).includes("/calls?"),
    );
    expect(
      new URL(requests.at(-1)![0], "http://app.test").searchParams.get(
        "offset",
      ),
    ).toBe("0");
    expect(
      new URL(requests.at(-1)![0], "http://app.test").searchParams.get(
        "task_id",
      ),
    ).toBe("task-1");
  });
});

it("clears discovered tools and cached history after authorization denial", async () => {
  let denied = false;
  fixtureFetch((url) =>
    denied
      ? Promise.resolve(new Response("{}", { status: 403 }))
      : url.includes("/calls?")
        ? Promise.resolve(
            new Response(
              JSON.stringify({
                items: [mcpCall()],
                total: 1,
                limit: 20,
                offset: 0,
                coverage: "m4_terminal_events",
              }),
            ),
          )
        : undefined,
  );
  const { client } = mount();
  fireEvent.click(await screen.findByRole("button", { name: "发现工具" }));
  expect(
    await screen.findByText("Read-only read_project_file"),
  ).toBeInTheDocument();
  denied = true;
  await act(async () => {
    await client.invalidateQueries({
      queryKey: scopedQueryKey("alice", "project-1", "mcp"),
    });
  });
  await waitFor(() =>
    expect(
      screen.queryByText("Read-only read_project_file"),
    ).not.toBeInTheDocument(),
  );
  expect(
    screen.queryByRole("link", { name: "task-1" }),
  ).not.toBeInTheDocument();
  expect(
    client
      .getQueriesData({ queryKey: scopedQueryKey("alice", "project-1", "mcp") })
      .every(([, data]) => data === undefined),
  ).toBe(true);
});

it("aborts discovery on project switch and discards its late response", async () => {
  let signal: AbortSignal | null | undefined;
  let finish: (value: Response) => void = () => undefined;
  fixtureFetch((url, init) => {
    if (!url.includes("/tools?")) return;
    signal = init?.signal;
    return new Promise<Response>((resolve) => {
      finish = resolve;
    });
  });
  const { client } = mount();
  fireEvent.click(await screen.findByRole("button", { name: "发现工具" }));
  await waitFor(() => expect(signal).toBeDefined());
  act(() => useWorkspaceStore.getState().selectProject("project-2"));
  expect(await screen.findByText("Project read-only MCP")).toBeInTheDocument();
  expect(signal?.aborted).toBe(true);
  await act(async () => {
    finish(new Response(JSON.stringify(mcpCheck)));
  });
  expect(
    screen.queryByText("Read-only read_project_file"),
  ).not.toBeInTheDocument();
  expect(
    client.getQueriesData({
      queryKey: scopedQueryKey("alice", "project-1", "mcp"),
    }),
  ).toEqual([]);
});

it("blocks duplicate checks and aborts the pending request on leaving", async () => {
  let signal: AbortSignal | null | undefined;
  const fetcher = fixtureFetch((url, init) => {
    if (!url.endsWith("/check")) return;
    signal = init?.signal;
    return new Promise<Response>(() => undefined);
  });
  const view = mount();
  fireEvent.click(await screen.findByRole("button", { name: "检查连接" }));
  expect(
    await within(
      screen.getByRole("region", { name: "受信任服务器" }),
    ).findByRole("button", { name: "检查中…" }),
  ).toBeDisabled();
  expect(
    fetcher.mock.calls.filter(([url]) => String(url).endsWith("/check")),
  ).toHaveLength(1);
  view.unmount();
  expect(signal?.aborted).toBe(true);
});

it.each([403, 404])(
  "stops all follow-up reads after discovery is refused with HTTP %s",
  async (status) => {
    const fetcher = fixtureFetch((url) =>
      url.includes("/tools?")
        ? Promise.resolve(new Response("{}", { status }))
        : undefined,
    );
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "发现工具" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "发现工具" }),
      ).not.toBeInTheDocument(),
    );
    expect(
      fetcher.mock.calls.filter(([url]) => String(url).includes("/servers?")),
    ).toHaveLength(1);
  },
);
