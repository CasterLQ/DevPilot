export const mcpServer = {
  server_id: "project-readonly",
  name: "Project read-only MCP",
  transport: "stdio",
  read_only: true,
  trust: "built_in",
  repository_configured: false,
  last_check: null,
};
export const mcpTools = [
  "get_project_summary",
  "list_project_files",
  "read_project_file",
  "search_project_files",
  "github_recent_commits",
  "github_open_issues",
].map((name) => ({
  name,
  description: `Read-only ${name}`,
  input_schema: { type: "object", properties: {}, additionalProperties: false },
  read_only: true,
  configured_available: !name.startsWith("github_"),
}));
export function mcpCall(fields: Record<string, unknown> = {}) {
  return {
    event_id: "event-1",
    task_id: "task-1",
    execution_id: "execution-1",
    stage: "Repo",
    server_id: "project-readonly",
    tool: "read_project_file",
    timestamp: 1793940000,
    status: "succeeded",
    duration_ms: 23,
    attribution: "recorded_mcp",
    ...fields,
  };
}

export const mcpCheck = {
  server_id: "project-readonly",
  status: "ok",
  checked_at: 1793940000,
  duration_ms: 42,
  tool_count: 6,
  error_code: null,
  tools: mcpTools,
};
