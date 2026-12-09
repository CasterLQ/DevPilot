"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, RefreshCw, Server } from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import { listMcpServers } from "@/services/mcp";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { projectPermissions } from "@/types/identity";
import { ApiError, type ProjectAccess } from "@/types/api";
import { McpInventory } from "./mcp-inventory";
import { McpCallHistory } from "./mcp-call-history";
import { mcpErrorMessage } from "./mcp-display";

export function McpCenter() {
  const identity = useIdentity();
  const activeProject = useWorkspaceStore((state) => state.projectId);
  const projectId = activeProject ?? identity.data?.projects[0]?.project_id;
  const project = identity.data?.projects.find((item) => item.project_id === projectId);
  if (identity.isPending) return <div className="page-stack"><h1 className="page-title">MCP 工具</h1><p>正在检查访问权限…</p></div>;
  if (identity.isError) return <div className="page-stack"><h1 className="page-title">MCP 工具</h1><p role="alert">{mcpErrorMessage(identity.error)}</p></div>;
  if (!project || !projectId) return <div className="page-stack"><h1 className="page-title">MCP 工具</h1><p>当前没有可访问的项目</p></div>;
  const userId = identity.data.user_id;
  return <ScopedMcpCenter key={`${identity.data.tenant_id}:${userId}:${projectId}:${project.role}`} userId={userId} projectId={projectId} projects={identity.data.projects} canCheck={projectPermissions(identity.data, projectId).checkMcp} />;
}

function ScopedMcpCenter({ userId, projectId, projects, canCheck }: { userId: string; projectId: string; projects: ProjectAccess[]; canCheck: boolean }) {
  const client = useQueryClient();
  const active = useRef(true);
  const [accessError, setAccessError] = useState<string | null>(null);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      const scope = scopedQueryKey(userId, projectId, "mcp");
      void client.cancelQueries({ queryKey: scope });
      client.removeQueries({ queryKey: scope });
    };
  }, [client, projectId, userId]);

  function onAccessError(error: unknown) {
    if (active.current && error instanceof ApiError && [401, 403, 404].includes(error.status)) setAccessError(error.message);
  }

  useEffect(() => {
    if (!accessError) return;
    const scope = scopedQueryKey(userId, projectId, "mcp");
    void client.cancelQueries({ queryKey: scope });
    client.removeQueries({ queryKey: scope });
  }, [accessError, client, projectId, userId]);

  const inventory = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "mcp", "servers"), enabled: !accessError,
    retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try { return await listMcpServers(projectId, signal); }
      catch (error) { if (!signal.aborted) onAccessError(error); throw error; }
    },
  });
  const server = !inventory.isError ? inventory.data?.servers[0] : undefined;
  return <div className="page-stack mcp-page">
    <div className="page-heading-row"><div><p className="eyebrow">TRUSTED TOOLS</p><h1 className="page-title">MCP 工具</h1><p className="page-description">查看项目的受信任工具与本人调用记录</p></div><button className="button" type="button" disabled={inventory.isFetching || Boolean(accessError)} onClick={() => void client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "mcp") })}><RefreshCw size={15} />刷新数据</button></div>
    <label className="mcp-project-label">当前项目<select className="workspace-select" aria-label="MCP 项目" value={projectId} onChange={(event) => {
      const selected = event.target.value;
      useWorkspaceStore.getState().selectProject(selected);
      window.history.pushState(null, "", `/mcp?${new URLSearchParams({ project: selected })}`);
    }}>{projects.map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}</select></label>
    {accessError ? <div className="workspace-alert workspace-alert-error" role="alert"><AlertCircle size={16} />{accessError}<button className="text-link" type="button" onClick={() => { setAccessError(null); void inventory.refetch(); }}>重新检查权限</button></div> : <>
      {inventory.isPending && <p role="status">正在读取服务器清单…</p>}
      {inventory.isError && <div className="workspace-alert workspace-alert-error" role="alert">{mcpErrorMessage(inventory.error)}<button className="text-link" type="button" onClick={() => void inventory.refetch()}>重新读取清单</button></div>}
      {server && <McpInventory server={server} userId={userId} projectId={projectId} canCheck={canCheck} onAccessError={onAccessError} />}
      {!inventory.isPending && !inventory.isError && !server && <section className="panel mcp-empty"><Server size={24} /><p>当前项目没有受信任服务器</p></section>}
      <McpCallHistory userId={userId} projectId={projectId} onAccessError={onAccessError} />
    </>}
  </div>;
}
