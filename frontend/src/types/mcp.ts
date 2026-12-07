import { z } from "zod";

export const MCP_SERVER_ID = "project-readonly";
export const MCP_TOOL_NAMES = [
  "get_project_summary",
  "list_project_files",
  "read_project_file",
  "read_file_lines",
  "search_project_files",
  "grep_symbol",
  "find_references",
  "git_diff_summary",
  "github_recent_commits",
  "github_open_issues",
  "github_open_prs",
  "github_pr_diff",
] as const;
export const McpToolNameSchema = z.enum(MCP_TOOL_NAMES);
export type McpToolName = z.infer<typeof McpToolNameSchema>;

export const McpToolSchema = z.object({
  name: McpToolNameSchema,
  description: z.string(),
  read_only: z.literal(true),
  configured_available: z.boolean(),
  input_schema: z.record(z.string(), z.unknown()),
});

export const McpCheckSchema = z.object({
  server_id: z.literal(MCP_SERVER_ID),
  status: z.string(),
  checked_at: z.number().nonnegative(),
  duration_ms: z.number().nonnegative(),
  tool_count: z.number().int().nonnegative(),
  error_code: z.string().nullable(),
  tools: z.array(McpToolSchema),
});
export const McpServerSchema = z.object({
  server_id: z.literal(MCP_SERVER_ID),
  name: z.string(),
  transport: z.literal("stdio"),
  read_only: z.literal(true),
  trust: z.literal("built_in"),
  repository_configured: z.boolean(),
  last_check: McpCheckSchema.nullable(),
});
export const McpInventorySchema = z.object({
  project_id: z.string(),
  servers: z.array(McpServerSchema).max(1),
});
export const McpDiscoverySchema = McpCheckSchema;
export const McpCallSchema = z.object({
  event_id: z.string(),
  execution_id: z.string(),
  task_id: z.string(),
  stage: z.string(),
  tool: z.string().min(1),
  status: z.string(),
  duration_ms: z.number().nonnegative().nullable(),
  timestamp: z.number().nonnegative(),
  server_id: z.literal(MCP_SERVER_ID),
  attribution: z.string(),
});
export const McpCallPageSchema = z.object({
  items: z.array(McpCallSchema),
  total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100),
  offset: z.number().int().nonnegative(),
  coverage: z.literal("m4_terminal_events"),
});
export type McpCheck = z.infer<typeof McpCheckSchema>;
export type McpServer = z.infer<typeof McpServerSchema>;
export type McpDiscovery = z.infer<typeof McpDiscoverySchema>;
export type McpCallPage = z.infer<typeof McpCallPageSchema>;
export type McpCallFilters = {
  task_id?: string;
  limit?: number;
  offset?: number;
};
