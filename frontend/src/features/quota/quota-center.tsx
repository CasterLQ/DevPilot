"use client";

import { useQuery } from "@tanstack/react-query";
import { useIdentity } from "@/hooks/use-identity";
import {
  resourceError,
  useResourceBoundary,
} from "@/hooks/use-resource-boundary";
import { getQuotaSummary } from "@/services/m6-operations";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { projectPermissions } from "@/types/identity";

export function QuotaCenter() {
  const identity = useIdentity();
  const projectId = useWorkspaceStore((state) => state.projectId);
  const project = identity.data?.projects.find(
    (item) => item.project_id === projectId,
  );
  const canRead = Boolean(
    identity.data && projectPermissions(identity.data, projectId).read,
  );
  const boundary = useResourceBoundary(
    identity.data?.user_id ?? "",
    projectId ?? "",
    "quota",
  );
  const query = useQuery({
    queryKey: scopedQueryKey(
      identity.data?.user_id ?? "",
      projectId ?? "",
      "quota",
    ),
    enabled: Boolean(project && canRead && !boundary.accessError),
    retry: false,
    queryFn: async ({ signal }) => {
      try {
        return await getQuotaSummary(projectId!, signal);
      } catch (error) {
        if (!signal.aborted) boundary.onError(error);
        throw error;
      }
    },
  });
  if (identity.isPending) return <p role="status">正在读取项目权限…</p>;
  if (identity.isError)
    return <p role="alert">{resourceError(identity.error)}</p>;
  if (!project || !canRead) return <p role="alert">当前项目没有配额读取权限</p>;
  return (
    <div className="page-stack">
      <div className="page-heading-row">
        <div>
          <h1 className="page-title">Token 配额</h1>
          <p className="page-description">{projectId} · UTC 自然日准入用量</p>
        </div>
        <button
          className="button"
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          刷新配额
        </button>
      </div>
      {query.isPending && <p role="status">正在读取实际额度与预留…</p>}
      {(query.isError || boundary.accessError) && (
        <p className="workspace-alert" role="alert">
          {boundary.accessError ?? resourceError(query.error)}
          {boundary.accessError && (
            <button
              className="text-link"
              onClick={() =>
                void boundary.retryAccess((signal) =>
                  getQuotaSummary(projectId!, signal),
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
          <p className="resource-hint">
            额度日期 {query.data.quota_day}{" "}
            UTC。未知调用会保留预留，不会自动退款。剩余额度为 0
            时新模型请求无法准入。
          </p>
          <section className="dashboard-grid" aria-label="配额桶">
            {query.data.buckets.map((bucket) => (
              <article className="panel insight-metric" key={bucket.scope}>
                <h2>
                  {bucket.scope === "TENANT" ? "租户共享额度" : "当前项目额度"}
                </h2>
                <strong>
                  {bucket.remaining_tokens.toLocaleString("zh-CN")}
                </strong>
                <p>剩余 Token / {bucket.token_limit.toLocaleString("zh-CN")}</p>
                <p>
                  已计费或保留{" "}
                  {bucket.charged_or_held_tokens.toLocaleString("zh-CN")}
                </p>
              </article>
            ))}
          </section>
          <section className="panel settings-section">
            <h2 className="panel-title">调用预留状态</h2>
            <div className="settings-projects">
              {query.data.reservations.map((item) => (
                <article key={item.state}>
                  <div>
                    <h3>{item.state}</h3>
                    <p>{item.count} 条当前项目预留</p>
                  </div>
                </article>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
