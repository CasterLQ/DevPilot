import { afterEach, describe, expect, it, vi } from "vitest";
import { checkMcpServer, discoverMcpTools, listMcpCalls, listMcpServers } from "@/services/mcp";
import { mcpCall, mcpCheck, mcpServer, mcpTools } from "./fixtures/mcp";

afterEach(() => vi.unstubAllGlobals());
function respond(body: unknown, status = 200) {
  const fetcher = vi.fn().mockImplementation(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

describe("MCP consumer contract", () => {
  it("loads a safe inventory without discovering or checking", async () => {
    const fetcher = respond({ project_id: "project-1", servers: [mcpServer] });
    const signal = new AbortController().signal;
    await expect(listMcpServers("project-1", signal)).resolves.toMatchObject({ servers: [{ last_check: null, repository_configured: false }] });
    expect(fetcher.mock.calls[0][0]).toBe("/api/proxy/devpilot/mcp/servers?project_id=project-1");
    expect(fetcher.mock.calls[0][1].signal).toBe(signal);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("discovers the actual six tools and preserves their input schemas", async () => {
    const fetcher = respond({ project_id: "project-1", server_id: "project-readonly", tools: mcpTools, check: mcpCheck });
    const result = await discoverMcpTools("project-1");
    expect(result.tools).toHaveLength(6);
    expect(result.tools.find((tool) => tool.name === "github_open_issues")).toMatchObject({ configured_available: false, input_schema: { additionalProperties: false } });
    expect(fetcher.mock.calls[0][0]).toContain("/project-readonly/tools?project_id=project-1");
  });

  it.each(["ok", "timeout", "unavailable", "future"])("preserves check status %s delivered over HTTP 200", async (status) => {
    const fetcher = respond({ ...mcpCheck, status, error_code: status === "timeout" ? "discovery_timeout" : null });
    const signal = new AbortController().signal;
    await expect(checkMcpServer("project-1", signal)).resolves.toMatchObject({ status });
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("/api/proxy/devpilot/mcp/servers/project-readonly/check");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ project_id: "project-1" });
    expect(init.signal).toBe(signal);
  });

  it("serializes call filters and paginates terminal events without exposing private bodies", async () => {
    const fetcher = respond({ items: [mcpCall({ attribution: "legacy_tool_name", arguments: { secret: "hidden" }, result: "hidden" })], total: 21, limit: 20, offset: 20 });
    const page = await listMcpCalls("project-1", { tool: "read_project_file", task_id: "task-1", limit: 20, offset: 20 });
    expect(Object.fromEntries(new URL(fetcher.mock.calls[0][0], "http://app.test").searchParams)).toEqual({ project_id: "project-1", server_id: "project-readonly", tool: "read_project_file", task_id: "task-1", limit: "20", offset: "20" });
    expect(page).toMatchObject({ total: 21, offset: 20, items: [{ attribution: "legacy_tool_name" }] });
    expect(page.items[0]).not.toHaveProperty("arguments");
    expect(page.items[0]).not.toHaveProperty("result");
  });

  it.each(["project_id", "server_id", "tool", "task_id"])("rejects a call page with mismatched %s", async (field) => {
    respond({ items: [mcpCall({ [field]: field === "tool" ? "list_project_files" : "other" })], total: 1, limit: 20, offset: 0 });
    await expect(listMcpCalls("project-1", { tool: "read_project_file", task_id: "task-1" })).rejects.toBeInstanceOf(Error);
  });

  it("rejects inventory and discovery scoped to another project", async () => {
    respond({ project_id: "other", servers: [mcpServer] });
    await expect(listMcpServers("project-1")).rejects.toMatchObject({ status: 409 });
    respond({ project_id: "other", server_id: "project-readonly", tools: mcpTools, check: mcpCheck });
    await expect(discoverMcpTools("project-1")).rejects.toMatchObject({ status: 409 });
  });

  it("rejects malformed schemas, duplicate discoveries, and invalid check servers", async () => {
    respond({ project_id: "project-1", server_id: "project-readonly", tools: [...mcpTools.slice(0, 5), mcpTools[0]], check: mcpCheck });
    await expect(discoverMcpTools("project-1")).rejects.toBeInstanceOf(Error);
    respond({ project_id: "project-1", server_id: "project-readonly", tools: mcpTools.map((tool) => ({ ...tool, input_schema: { type: "object", additionalProperties: true } })), check: mcpCheck });
    await expect(discoverMcpTools("project-1")).rejects.toBeInstanceOf(Error);
    respond({ ...mcpCheck, server_id: "untrusted" });
    await expect(checkMcpServer("project-1")).rejects.toBeInstanceOf(Error);
  });

  it.each([401, 403, 404, 422, 503])("surfaces HTTP %s without a hidden retry or upstream details", async (status) => {
    const fetcher = respond({ detail: "private sentinel" }, status);
    const error = await discoverMcpTools("project-1").catch((error: Error) => error);
    expect(error).toMatchObject({ status });
    expect((error as Error).message).not.toContain("sentinel");
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it("discards a late decoded check response when aborted", async () => {
    const controller = new AbortController();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => { controller.abort(); return mcpCheck; } }));
    await expect(checkMcpServer("project-1", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
  });
});
