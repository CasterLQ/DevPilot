import { projectPermissions, type ControlIdentity } from "@/types/identity";

export function moduleAccess(
  pathname: string,
  identity: ControlIdentity,
  projectId: string | null,
) {
  if (pathname === "/settings" || pathname === "/dashboard")
    return { ready: true, reason: "" };
  const permission = projectPermissions(identity, projectId);
  if (!permission.read) return { ready: false, reason: "当前项目没有访问权限" };
  if (pathname === "/approvals") {
    if (!identity.capabilities.governance_backend || permission.role === "READER")
      return { ready: false, reason: "当前部署或角色未开放治理账本" };
    return { ready: true, reason: "" };
  }
  if (pathname === "/diagnostics" && !permission.diagnostics)
    return { ready: false, reason: "运行诊断仅对当前项目管理员开放" };
  if (pathname === "/diagnostics") return { ready: true, reason: "" };
  if (pathname === "/quota" && permission.read)
    return { ready: true, reason: "" };
  const capability =
    pathname === "/knowledge"
      ? identity.capabilities.knowledge
      : pathname === "/memory"
        ? identity.capabilities.memory
        : pathname === "/mcp"
          ? identity.capabilities.mcp_readonly
          : identity.capabilities.analysis;
  if (
    [
      "/workspace",
      "/tasks",
      "/knowledge",
      "/memory",
      "/mcp",
      "/observability",
    ].includes(pathname) &&
    capability
  )
    return { ready: true, reason: "" };
  if (pathname === "/diagnostics" || pathname === "/quota")
    return { ready: false, reason: "当前项目没有访问权限" };
  if (!capability) return { ready: false, reason: "当前部署未开放此能力" };
  return { ready: false, reason: "此页面正在接入新版接口" };
}
