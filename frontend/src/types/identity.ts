import { z } from "zod";

export const ControlIdentitySchema = z.object({
  tenant_id: z.string().min(1),
  user_id: z.string().min(1),
  projects: z.array(
    z.object({ project_id: z.string().min(1), role: z.string().min(1) }),
  ),
  capabilities: z.object({
    analysis: z.boolean(),
    knowledge: z.boolean(),
    memory: z.boolean(),
    mcp_readonly: z.boolean(),
    governance_backend: z.boolean().default(false),
    governance: z.boolean(),
    github_writer: z.boolean(),
  }),
});
export type ControlIdentity = z.infer<typeof ControlIdentitySchema>;
export type ProjectRole = "ANALYST" | "ADMIN" | "READER";
export const roleLabels: Record<string, string> = {
  ANALYST: "分析成员",
  ADMIN: "管理员",
  READER: "只读成员",
};

export function projectPermissions(
  identity: ControlIdentity,
  projectId: string | null,
) {
  const role = identity.projects.find(
    (project) => project.project_id === projectId,
  )?.role;
  const read = ["ANALYST", "ADMIN", "READER"].includes(role ?? "");
  const write = role === "ANALYST" || role === "ADMIN";
  const capability = identity.capabilities;
  return {
    role: role ?? null,
    read,
    analyze: write && capability.analysis,
    knowledge: read && capability.knowledge,
    editKnowledge: write && capability.knowledge,
    memory: read && capability.memory,
    editMemory: write && capability.memory,
    mcp: read && capability.mcp_readonly,
    checkMcp: write && capability.mcp_readonly,
    governance: write && capability.governance,
    propose: write && capability.governance && capability.github_writer,
    approve:
      role === "ADMIN" && capability.governance && capability.github_writer,
    diagnostics: role === "ADMIN",
  };
}
