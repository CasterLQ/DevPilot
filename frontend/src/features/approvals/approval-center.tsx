"use client";

import { useCallback, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useIdentity } from "@/hooks/use-identity";
import { listApprovals } from "@/services/approvals";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { ApiError, type ApprovalExecutionState, type ProjectAccess } from "@/types/api";
import { ApprovalDetail } from "./approval-detail";

export function ApprovalCenter() {
  const identity = useIdentity();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const projectId = selectedProject ?? identity.data?.projects[0]?.project_id;
  const project = identity.data?.projects.find((item) => item.project_id === projectId);
  if (identity.isPending) return <div className="page-stack"><h1 className="page-title">审批中心</h1><p>正在检查审批权限…</p></div>;
  if (identity.isError) return <div className="workspace-alert" role="alert">{identity.error.message}</div>;
  if (!project || !projectId) return <div className="page-stack"><h1 className="page-title">审批中心</h1><p>当前没有可访问的项目</p></div>;
  if (!project.roles.some((role) => ["developer", "approver"].includes(role))) return <div className="workspace-alert" role="alert">当前项目没有审批读取权限</div>;
  return <ScopedApprovalCenter key={`${identity.data.user_id}:${projectId}:${project.roles.join(",")}`} userId={identity.data.user_id} projectId={projectId} roles={project.roles} projects={identity.data.projects} />;
}

function ScopedApprovalCenter({ userId, projectId, roles, projects }: { userId: string; projectId: string; roles: string[]; projects: ProjectAccess[] }) {
  const client = useQueryClient();
  const [filter, setFilter] = useState<ApprovalExecutionState | "">("");
  const [offset, setOffset] = useState(0);
  const [selectedId, setSelectedId] = useState<string>();
  const [accessError, setAccessError] = useState<string | null>(null);
  const onAccessDenied = useCallback((message: string) => setAccessError(message), [setAccessError]);
  useEffect(() => {
    const clear = () => {
      const keys = accessError
        ? [scopedQueryKey(userId, projectId)]
        : ["approval", "approvals"].map((resource) => scopedQueryKey(userId, projectId, resource));
      for (const key of keys) {
        void client.cancelQueries({ queryKey: key }); client.removeQueries({ queryKey: key });
      }
    };
    if (accessError) clear();
    return clear;
  }, [accessError, client, projectId, userId]);
  const list = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "approvals", filter, offset), enabled: !accessError, retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try { return await listApprovals(projectId, { execution_state: filter || undefined, limit: 20, offset }, signal); }
      catch (error) { if (error instanceof ApiError && [401, 403, 404].includes(error.status)) onAccessDenied(error.message); throw error; }
    },
  });
  const page = !accessError && !list.isError ? list.data : undefined;
  const selected = page?.approvals.find((item) => item.approval_id === selectedId) ?? page?.approvals[0];
  return <div className="page-stack">
    <div className="page-heading-row"><div><p className="eyebrow">HUMAN REVIEW</p><h1 className="page-title">审批中心</h1><p className="page-description">核对固定快照、审批决定与实际执行结果</p></div><button className="button" aria-label="刷新审批列表" type="button" disabled={list.isFetching || Boolean(accessError)} onClick={() => void list.refetch()}>刷新审批列表</button></div>
    <div className="governance-filter-row"><label>项目<select className="workspace-select" aria-label="审批项目" value={projectId} onChange={(event) => useWorkspaceStore.getState().selectProject(event.target.value)}>{projects.map((project) => <option key={project.project_id} value={project.project_id}>{project.project_id}</option>)}</select></label><label>审批状态<select className="workspace-select" aria-label="审批状态筛选" value={filter} onChange={(event) => { setFilter(event.target.value as ApprovalExecutionState | ""); setOffset(0); setSelectedId(undefined); }}><option value="">全部状态</option>{["pending", "ready", "rejected", "expired", "revoked", "consumed"].map((state) => <option key={state} value={state}>{state}</option>)}</select></label></div>
    {accessError ? <div className="workspace-alert workspace-alert-error" role="alert">{accessError}<button className="text-link" type="button" onClick={() => { setAccessError(null); void list.refetch(); }}>重新检查权限</button></div> : <>
      {list.isError && <div className="workspace-alert workspace-alert-error" role="alert">{list.error instanceof ApiError ? list.error.message : "审批列表暂时不可用"}<button className="text-link" type="button" onClick={() => void list.refetch()}>重试</button></div>}
      <section className="approval-layout panel">
        <div className="approval-list-column"><div className="approval-list-header"><span>审批请求</span><span>{page?.total ?? "—"}</span></div>
          {list.isPending && <p className="inspector-empty">正在读取审批列表…</p>}
          {page?.approvals.length === 0 && <div className="approval-empty"><ShieldCheck size={20} /><span>本页没有审批记录，共 {page.total} 条</span></div>}
          {page?.approvals.map((preview) => <button key={preview.approval_id} className={`approval-list-item ${selected?.approval_id === preview.approval_id ? "approval-item-selected" : ""}`} type="button" onClick={() => setSelectedId(preview.approval_id)}><span className="approval-status-dot" /><span className="approval-item-copy"><span className="approval-item-title">{preview.payload.title}</span><span className="approval-item-meta">{preview.payload.repository} · {preview.execution_state}</span></span><span className="approval-item-version">v{preview.version}</span></button>)}
          {page && <div className="governance-pagination"><button type="button" className="text-link" disabled={!offset || list.isFetching} onClick={() => { setOffset(Math.max(0, offset - page.limit)); setSelectedId(undefined); }}>上一页</button><span>第 {Math.floor(offset / page.limit) + 1} 页 · 共 {page.total} 条</span><button type="button" className="text-link" disabled={offset + page.limit >= page.total || list.isFetching} onClick={() => { setOffset(offset + page.limit); setSelectedId(undefined); }}>下一页</button></div>}
        </div>
        <div className="approval-detail-column">{selected ? <ApprovalDetail key={selected.approval_id} approvalId={selected.approval_id} userId={userId} projectId={projectId} roles={roles} onAccessDenied={onAccessDenied} /> : <div className="approval-empty approval-detail-empty"><ShieldCheck size={24} /><span>选择审批记录查看固定快照</span></div>}</div>
      </section>
    </>}
  </div>;
}
