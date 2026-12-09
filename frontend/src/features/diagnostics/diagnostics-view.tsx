"use client";

import { useQuery } from "@tanstack/react-query";
import { useIdentity } from "@/hooks/use-identity";
import {
  resourceError,
  useResourceBoundary,
} from "@/hooks/use-resource-boundary";
import { getDiagnostics } from "@/services/m6-operations";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { projectPermissions } from "@/types/identity";

export function DiagnosticsView() {
  const identity = useIdentity();
  const projectId = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find(
    (item) => item.project_id === projectId,
  );
  const allowed = Boolean(
    identity.data && projectPermissions(identity.data, projectId).diagnostics,
  );
  const boundary = useResourceBoundary(
    identity.data?.user_id ?? "",
    projectId ?? "",
    "diagnostics",
  );
  const query = useQuery({
    queryKey: scopedQueryKey(
      identity.data?.user_id ?? "",
      projectId ?? "",
      "diagnostics",
    ),
    enabled: Boolean(project && allowed && !boundary.accessError),
    retry: false,
    queryFn: async ({ signal }) => {
      try {
        return await getDiagnostics(projectId!, signal);
      } catch (error) {
        if (!signal.aborted) boundary.onError(error);
        throw error;
      }
    },
  });
  if (identity.isPending) return <p role="status">正在读取管理员权限…</p>;
  if (identity.isError)
    return <p role="alert">{resourceError(identity.error)}</p>;
  if (!project || !allowed)
    return <p role="alert">运维诊断仅对当前项目管理员开放</p>;
  return (
    <div className="page-stack">
      <div className="page-heading-row">
        <div>
          <h1 className="page-title">运行诊断</h1>
          <p className="page-description">
            {projectId} · Java 控制面与执行引擎摘要
          </p>
        </div>
        <button
          className="button"
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          刷新诊断
        </button>
      </div>
      {query.isPending && <p role="status">正在读取项目运行状态…</p>}
      {(query.isError || boundary.accessError) && (
        <p className="workspace-alert" role="alert">
          {boundary.accessError ?? resourceError(query.error)}
          {boundary.accessError && (
            <button
              className="text-link"
              onClick={() =>
                void boundary.retryAccess((signal) =>
                  getDiagnostics(projectId!, signal),
                )
              }
            >
              重新检查权限
            </button>
          )}
        </p>
      )}
      {!boundary.accessError && query.data && (
        <>
          <section className="panel settings-section">
            <h2 className="panel-title">任务生命周期</h2>
            <div className="settings-projects">
              {query.data.tasks.map((item) => (
                <article key={item.lifecycle}>
                  <div>
                    <h3>{item.lifecycle}</h3>
                    <p>{item.count} 个任务</p>
                  </div>
                </article>
              ))}
            </div>
          </section>
          <section className="panel settings-section">
            <h2 className="panel-title">控制 Outbox</h2>
            <div className="settings-projects">
              {query.data.outbox.map((item) => (
                <article key={item.status}>
                  <div>
                    <h3>{item.status}</h3>
                    <p>
                      {item.count} 条 · 最高重试 {item.maximum_attempts ?? "—"}
                    </p>
                  </div>
                </article>
              ))}
            </div>
          </section>
          <section className="panel settings-section">
            <h2 className="panel-title">GitHub Webhook 接收记录</h2>
            <p className="resource-hint">
              Webhook 固定签名入口由 Java
              服务端配置。配置开关与密钥不提供浏览器查询或编辑。
            </p>
            {query.data.webhook.length ? (
              <div className="settings-projects">
                {query.data.webhook.map((item) => (
                  <article key={item.status}>
                    <div>
                      <h3>{item.status}</h3>
                      <p>{item.count} 条投递</p>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p>当前项目没有可见投递记录。</p>
            )}
          </section>
          <section className="panel settings-section">
            <h2 className="panel-title">Token 预留额度</h2>
            <p>当前未知策略 {query.data.quota.unknown_policy}</p>
            <p>租户与项目额度按 UTC 日期结算。</p>
            <div className="settings-projects">
              {query.data.quota.buckets.map((item) => (
                <article key={item.scope}>
                  <div>
                    <h3>{item.scope}</h3>
                    <p>
                      {item.charged_or_held_tokens} 已计费或保留 ·{" "}
                      {item.remaining_tokens} 剩余
                    </p>
                  </div>
                </article>
              ))}
            </div>
          </section>
          <section className="panel settings-section">
            <h2 className="panel-title">死信队列归属</h2>
            <p>项目消息数 {query.data.dlq.project_message_count ?? "未提供"}</p>
            <p className="resource-hint">{query.data.dlq.coverage}</p>
          </section>
          <details className="panel settings-section">
            <summary>执行引擎状态</summary>
            <pre className="report-text">
              {JSON.stringify(query.data.engine, null, 2)}
            </pre>
          </details>
        </>
      )}
    </div>
  );
}
