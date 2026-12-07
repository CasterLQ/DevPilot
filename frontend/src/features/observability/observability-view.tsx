"use client";
import { useState } from "react";
import Link from "next/link";
import { useIdentity } from "@/hooks/use-identity";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { BasicInsights } from "@/features/insights/basic-insights";
import { projectPermissions } from "@/types/identity";

export function ObservabilityView() {
  const identity = useIdentity();
  const projectId = useWorkspaceStore((state) => state.projectId);
  const [taskId, setTaskId] = useState("");
  if (identity.isPending) return <p>正在读取观测权限…</p>;
  if (identity.isError) return <p role="alert">{identity.error.message}</p>;
  if (!projectId || !projectPermissions(identity.data, projectId).read)
    return <p role="alert">当前项目没有观测权限</p>;
  return (
    <div className="page-stack">
      <div>
        <h1 className="page-title">可观测性</h1>
        <p className="page-description">{projectId} · 本人任务与请求用量</p>
      </div>
      <BasicInsights
        key={`${identity.data.tenant_id}:${identity.data.user_id}:${projectId}`}
        userId={identity.data.user_id}
        projectId={projectId}
      />
      <section className="panel settings-section">
        <h2 className="panel-title">查看执行轨迹</h2>
        <label className="form-label">
          任务 ID
          <input
            className="workspace-input"
            aria-label="观测任务 ID"
            value={taskId}
            maxLength={128}
            onChange={(event) => setTaskId(event.target.value)}
          />
        </label>
        {/^[a-zA-Z0-9_-]{1,128}$/.test(taskId.trim()) && (
          <Link
            className="button"
            href={`/workspace?${new URLSearchParams({ project: projectId, task: taskId.trim() })}`}
          >
            打开持久执行轨迹
          </Link>
        )}
        <p>
          <Link
            className="text-link"
            href={`/tasks?project=${encodeURIComponent(projectId)}`}
          >
            从任务中心选择
          </Link>
        </p>
      </section>
    </div>
  );
}
