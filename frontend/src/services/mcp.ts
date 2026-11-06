import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import { MCP_SERVER_ID, McpCallPageSchema, McpCheckSchema, McpDiscoverySchema, McpInventorySchema, type McpCallFilters } from "@/types/mcp";

const base = "/api/proxy/devpilot/mcp";

export async function listMcpServers(projectId: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId });
  const inventory = McpInventorySchema.parse(await apiJson<unknown>(`${base}/servers?${query}`, { signal }));
  if (inventory.project_id !== projectId) throw new ApiError(409, "MCP项目作用域不一致，请重新读取");
  return inventory;
}

export async function discoverMcpTools(projectId: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId });
  const discovery = McpDiscoverySchema.parse(await apiJson<unknown>(`${base}/servers/${MCP_SERVER_ID}/tools?${query}`, { signal }));
  if (discovery.project_id !== projectId) throw new ApiError(409, "MCP工具项目作用域不一致，请重新读取");
  return discovery;
}

export async function checkMcpServer(projectId: string, signal?: AbortSignal) {
  return McpCheckSchema.parse(await apiJson<unknown>(`${base}/servers/${MCP_SERVER_ID}/check`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId }), signal,
  }));
}

export async function listMcpCalls(projectId: string, filters: McpCallFilters = {}, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId, server_id: MCP_SERVER_ID, limit: String(filters.limit ?? 20), offset: String(filters.offset ?? 0) });
  if (filters.tool) query.set("tool", filters.tool);
  if (filters.task_id) query.set("task_id", filters.task_id);
  const page = McpCallPageSchema.parse(await apiJson<unknown>(`${base}/calls?${query}`, { signal }));
  if (page.items.some((item) => item.project_id !== projectId || (filters.tool && item.tool !== filters.tool) || (filters.task_id && item.task_id !== filters.task_id))) {
    throw new ApiError(409, "MCP调用历史作用域不一致，请重新读取");
  }
  return page;
}
