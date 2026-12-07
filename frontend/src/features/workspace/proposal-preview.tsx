"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { getProposalSource } from "@/services/proposal-source";
import {
  createGovernanceAction,
  listGovernanceActions,
} from "@/services/m5-governance";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import type { TaskView } from "@/types/api";
import type { GovernanceAction } from "@/types/m5-governance";
import { GovernanceSnapshot } from "@/features/approvals/governance-snapshot";

export function ProposalPreview({
  task,
  userId,
  projectId,
  onAccessDenied,
}: {
  task: TaskView;
  userId: string;
  projectId: string;
  onAccessDenied?: (message: string) => void;
}) {
  const source = getProposalSource(task, projectId);
  if (!source) return null;
  return (
    <ScopedProposalPreview
      key={`${userId}:${projectId}:${task.task_id}`}
      taskId={task.task_id}
      userId={userId}
      projectId={projectId}
      source={source}
      onAccessDenied={onAccessDenied}
    />
  );
}

function ScopedProposalPreview({
  taskId,
  userId,
  projectId,
  source,
  onAccessDenied,
}: {
  taskId: string;
  userId: string;
  projectId: string;
  source: {
    repository: string;
    title: string;
    recommendation: string;
    evidence: string[];
  };
  onAccessDenied?: (message: string) => void;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<GovernanceAction | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const requestKey = useRef(crypto.randomUUID());
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const existing = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "governance", "source", taskId),
    enabled: open && !created,
    retry: false,
    queryFn: async ({ signal }) => {
      try {
        const result = await listGovernanceActions(
          projectId,
          { sourceTaskId: taskId, limit: 1 },
          signal,
        );
        return result.items[0] ?? null;
      } catch (reason) {
        if (
          reason instanceof Error &&
          "status" in reason &&
          [401, 403, 404].includes(Number(reason.status))
        )
          onAccessDenied?.(reason.message);
        throw reason;
      }
    },
  });
  async function submit() {
    if (submitting) return;
    setSubmitting(true);
    setError("");
    const controller = new AbortController();
    request.current = controller;
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    try {
      const action = await createGovernanceAction(
        taskId,
        projectId,
        requestKey.current,
        controller.signal,
      );
      controller.signal.throwIfAborted();
      const scope = useWorkspaceStore.getState();
      if (scope.userId !== userId || scope.projectId !== projectId) return;
      setCreated(action);
      await client.invalidateQueries({
        queryKey: scopedQueryKey(userId, projectId, "governance"),
      });
    } catch (reason) {
      if (!controller.signal.aborted)
        setError(
          reason instanceof Error
            ? reason.message
            : "结果待确认，请重新核对动作账本",
        );
    } finally {
      unregister();
      if (request.current === controller) request.current = null;
      if (!controller.signal.aborted) setSubmitting(false);
    }
  }
  const action = created ?? existing.data;
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <div className="proposal-entry">
        <DialogTrigger asChild>
          <button type="button" className="button">
            创建治理提案
          </button>
        </DialogTrigger>
        <span>使用当前成功分析报告生成固定动作快照</span>
      </div>
      <DialogContent>
        <DialogTitle className="panel-title">创建治理动作</DialogTitle>
        <DialogDescription className="proposal-description">
          核对后端生成的完整固定内容，再前往审批中心继续处理。
        </DialogDescription>
        {existing.isPending && !created && (
          <p role="status">正在核对已有治理动作…</p>
        )}
        {existing.isError && (
          <p className="workspace-alert" role="alert">
            {existing.error.message}
            <button
              className="text-link"
              onClick={() => void existing.refetch()}
            >
              重试核对
            </button>
          </p>
        )}
        {!action && !existing.isPending && !existing.isError && (
          <section className="proposal-candidate">
            <h3>来源分析</h3>
            <dl className="proposal-facts">
              <dt>仓库</dt>
              <dd>{source.repository}</dd>
              <dt>报告问题</dt>
              <dd>{source.title}</dd>
              <dt>来源任务</dt>
              <dd>{taskId}</dd>
            </dl>
            <p>
              后端会重新核对当前 execution、报告
              artifact、证据与受信任仓库配置。
            </p>
          </section>
        )}
        {action && <GovernanceSnapshot action={action} />}
        {error && (
          <p className="workspace-alert workspace-alert-error" role="alert">
            {error}
          </p>
        )}
        {!action && (
          <div className="proposal-controls">
            <button
              className="button button-primary"
              disabled={submitting || existing.isPending || existing.isError}
              onClick={() => void submit()}
            >
              {submitting
                ? "提交中…"
                : error
                  ? "沿用本次请求重试"
                  : "确认创建提案"}
            </button>
            <button
              className="button"
              disabled={existing.isFetching}
              onClick={() => void existing.refetch()}
            >
              重新核对已有动作
            </button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
