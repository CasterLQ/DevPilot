"use client";

import { z } from "zod";
import { useQuery } from "@tanstack/react-query";
import { apiJson } from "@/services/api-client";
import {
  useResourceBoundary,
  resourceError,
} from "@/hooks/use-resource-boundary";
import { scopedQueryKey } from "@/stores/workspace-store";

const count = z.number().int().nonnegative();
export const BasicInsightsSchema = z.object({
  totals: z.object({ tasks: count, completed: count, failed: count }),
  duration_basis: z.literal("task_wall_time_including_queue"),
  duration: z.object({
    measured_tasks: count,
    average_task_wall_ms: z.number().nonnegative().nullable(),
  }),
  usage: z.object({
    reported_requests: count,
    missing_requests: count,
    input_tokens: count.nullable(),
    output_tokens: count.nullable(),
    status: z.enum(["reported", "partial", "unavailable"]),
  }),
});

export function BasicInsights({
  userId,
  projectId,
}: {
  userId: string;
  projectId: string;
}) {
  const boundary = useResourceBoundary(userId, projectId, "insights");
  const summary = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "insights"),
    retry: false,
    enabled: !boundary.accessError,
    queryFn: async ({ signal }) => {
      try {
        return BasicInsightsSchema.parse(
          await apiJson<unknown>(
            `/api/proxy/v1/insights?${new URLSearchParams({ project_id: projectId })}`,
            { signal },
          ),
        );
      } catch (error) {
        if (!signal.aborted) boundary.onError(error);
        throw error;
      }
    },
  });
  const data =
    !summary.isError && !boundary.accessError ? summary.data : undefined;
  const usage = data?.usage;
  const metrics = [
    ["任务总数", data?.totals.tasks, "当前项目本人任务"],
    ["业务完成", data?.totals.completed, "task_completed=true"],
    ["执行失败", data?.totals.failed, "FAILED 状态"],
    [
      "平均任务耗时",
      data?.duration.average_task_wall_ms == null
        ? null
        : `${data.duration.average_task_wall_ms.toFixed(0)} ms`,
      "创建至终态，包含排队",
    ],
    [
      "输入 Token",
      usage?.status === "unavailable" ? null : usage?.input_tokens,
      "已报告的实际用量",
    ],
    [
      "输出 Token",
      usage?.status === "unavailable" ? null : usage?.output_tokens,
      "已报告的实际用量",
    ],
  ];
  return (
    <section className="page-stack" aria-label="基础执行统计">
      <div className="resource-action-row">
        <h2 className="panel-title">执行统计</h2>
        <button
          className="button"
          disabled={summary.isFetching}
          onClick={() =>
            boundary.accessError
              ? void boundary.retryAccess((signal) =>
                  apiJson(
                    `/api/proxy/v1/insights?${new URLSearchParams({ project_id: projectId })}`,
                    { signal },
                  ),
                )
              : void summary.refetch()
          }
        >
          刷新统计
        </button>
      </div>
      {summary.isPending && !boundary.accessError && (
        <p role="status">正在读取统计…</p>
      )}
      {(summary.isError || boundary.accessError) && (
        <p role="alert" className="workspace-alert">
          {boundary.accessError ?? resourceError(summary.error)}
        </p>
      )}
      {data && (
        <>
          <div className="dashboard-grid">
            {metrics.map(([label, value, note]) => (
              <article key={String(label)} className="panel insight-metric">
                <h3>{label}</h3>
                <strong
                  data-testid={
                    label === "任务总数"
                      ? "basic-task-total"
                      : label === "输入 Token"
                        ? "basic-input-tokens"
                        : undefined
                  }
                >
                  {value == null ? "未采集" : value}
                </strong>
                <p>{note}</p>
              </article>
            ))}
          </div>
          <p className="resource-hint">
            耗时样本 {data.duration.measured_tasks} 个任务。用量
            {usage?.status === "partial"
              ? "部分采集"
              : usage?.status === "unavailable"
                ? "未采集"
                : "已采集"}
            ，已报告 {usage?.reported_requests} 个请求，缺失{" "}
            {usage?.missing_requests} 个请求。
          </p>
        </>
      )}
    </section>
  );
}
