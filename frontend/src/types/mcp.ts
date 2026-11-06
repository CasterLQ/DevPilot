import { z } from "zod";

export const MCP_SERVER_ID = "project-readonly";
export const MCP_TOOL_NAMES = [
  "get_project_summary", "list_project_files", "read_project_file", "search_project_files",
  "github_recent_commits", "github_open_issues",
] as const;
export const McpToolNameSchema = z.enum(MCP_TOOL_NAMES);
export type McpToolName = z.infer<typeof McpToolNameSchema>;

export const McpCheckSchema = z.object({
  check_id: z.string().min(1), server_id: z.literal(MCP_SERVER_ID), status: z.string().min(1),
  checked_at: z.number().nonnegative(), duration_ms: z.number().nonnegative(),
  tool_count: z.number().int().nonnegative(), error_code: z.string().nullable(),
});
export const McpServerSchema = z.object({
  server_id: z.literal(MCP_SERVER_ID), name: z.string(), transport: z.literal("stdio"),
  read_only: z.literal(true), trust: z.literal("built_in"), repository_configured: z.boolean(),
  last_check: McpCheckSchema.nullable(),
});
export const McpInventorySchema = z.object({ project_id: z.string().min(1), servers: z.array(McpServerSchema).max(1) });
export const McpToolSchema = z.object({
  name: McpToolNameSchema, description: z.string(), read_only: z.literal(true), configured_available: z.boolean(),
  input_schema: z.object({
    type: z.literal("object"), properties: z.record(z.string(), z.unknown()),
    additionalProperties: z.literal(false), required: z.array(z.string()).optional(),
  }).passthrough(),
});
export const McpDiscoverySchema = z.object({
  project_id: z.string().min(1), server_id: z.literal(MCP_SERVER_ID), check: McpCheckSchema,
  tools: z.array(McpToolSchema).length(6).refine((tools) => new Set(tools.map((tool) => tool.name)).size === 6),
});
export const McpCallSchema = z.object({
  event_id: z.string().min(1), task_id: z.string().min(1), run_id: z.string().min(1), project_id: z.string().min(1),
  attempt_no: z.number().int().positive(), server_id: z.literal(MCP_SERVER_ID), tool: McpToolNameSchema,
  timestamp: z.number().nonnegative(), status: z.string(), duration_ms: z.number().nonnegative().nullable(),
  attribution: z.string(),
});
export const McpCallPageSchema = z.object({
  items: z.array(McpCallSchema), total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100), offset: z.number().int().nonnegative(),
});

export type McpCheck = z.infer<typeof McpCheckSchema>;
export type McpServer = z.infer<typeof McpServerSchema>;
export type McpDiscovery = z.infer<typeof McpDiscoverySchema>;
export type McpCallPage = z.infer<typeof McpCallPageSchema>;
export type McpCallFilters = { tool?: McpToolName; task_id?: string; limit?: number; offset?: number };
