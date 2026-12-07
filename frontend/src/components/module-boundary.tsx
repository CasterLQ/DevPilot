"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useIdentity } from "@/hooks/use-identity";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { moduleAccess } from "@/services/module-access";
import { roleLabels } from "@/types/identity";
import { projectPermissions } from "@/types/identity";
import { BasicInsights } from "@/features/insights/basic-insights";

export function ModuleBoundary({ children }: { children: ReactNode }) {
  const identity = useIdentity();
  const pathname = usePathname() ?? "/dashboard";
  const params = useSearchParams();
  const projectId = useWorkspaceStore((state) => state.projectId);
  const selectProject = useWorkspaceStore((state) => state.selectProject);
  if (identity.isPending) return <p className="resource-state">正在读取工作空间…</p>;
  if (identity.isError) return <div className="workspace-alert" role="alert">账户信息读取失败。<button className="text-link" onClick={() => void identity.refetch()}>重新读取</button></div>;
  const data = identity.data;
  const requestedProject = params.get("project");
  if (requestedProject && !data.projects.some((item) => item.project_id === requestedProject)) return <p role="alert" className="workspace-alert">当前账号没有该项目的访问权限。</p>;
  if (requestedProject && requestedProject !== projectId) return <p className="resource-state">正在切换项目…</p>;
  const project = data.projects.find((item) => item.project_id === projectId);
  if (pathname === "/dashboard") return <div className="page-stack">
    <div><h1 className="page-title">工作空间总览</h1><p className="page-description">当前账户与项目能力</p></div>
    <section className="panel settings-section"><div className="settings-account"><span>租户 / 账户</span><strong>{data.tenant_id} / {data.user_id}</strong></div>
      <label className="form-label" htmlFor="overview-project">授权项目</label><select id="overview-project" className="workspace-input" value={project?.project_id ?? ""} onChange={(event) => { selectProject(event.target.value); const query = new URLSearchParams({ project: event.target.value }); window.history.pushState(null, "", `/dashboard?${query}`); }}>
        {data.projects.map((item) => <option key={item.project_id} value={item.project_id}>{item.project_id} · {roleLabels[item.role] ?? item.role}</option>)}
      </select>{!data.projects.length && <p className="resource-hint">当前没有已授权项目，请联系管理员。</p>}
    </section>
    <section className="panel settings-section"><h2 className="panel-title">部署能力</h2><div className="settings-projects">
      {Object.entries({ analysis: "研发分析", knowledge: "知识库", memory: "长期记忆", mcp_readonly: "只读 MCP", governance: "治理", github_writer: "GitHub 写入" }).map(([key, label]) => <article key={key}><div><h3>{label}</h3><p>{data.capabilities[key as keyof typeof data.capabilities] ? "服务已启用" : "服务未启用"}</p></div></article>)}
    </div></section>
    {project && projectPermissions(data, projectId).read && data.capabilities.analysis && <BasicInsights key={`${data.tenant_id}:${data.user_id}:${projectId}`} userId={data.user_id} projectId={project.project_id} />}
    <section className="panel settings-section"><h2 className="panel-title">工作空间入口</h2><div className="result-actions"><Link className="button button-primary" href={`/workspace?project=${encodeURIComponent(projectId ?? "")}`}>打开 Agent 工作台</Link><Link className="button" href={`/tasks?project=${encodeURIComponent(projectId ?? "")}`}>查看我的任务</Link><Link className="text-link" href="/knowledge">项目知识库</Link><Link className="text-link" href="/memory">记忆管理</Link><Link className="text-link" href="/mcp">MCP 工具</Link></div></section>
  </div>;
  const access = moduleAccess(pathname, data, project?.project_id ?? null);
  if (!access.ready) return <section className="panel settings-section"><h1 className="page-title">{access.reason}</h1><p className="resource-hint">可在总览查看当前项目与部署能力。</p><Link className="text-link" href="/dashboard">返回总览</Link></section>;
  return children;
}
