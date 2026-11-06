"use client";

import { useState } from "react";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { useProposal } from "@/hooks/use-proposal";
import { getProposalSource } from "@/services/proposal-source";
import type { TaskView } from "@/types/api";
import { ProposalSnapshot } from "./proposal-snapshot";

export function ProposalPreview({ task, userId, projectId, onAccessDenied }: { task: TaskView; userId: string; projectId: string; onAccessDenied?: (message: string) => void }) {
  const source = getProposalSource(task, projectId);
  if (!source) return null;
  return <ScopedProposalPreview key={`${userId}:${projectId}:${task.task_id}`} source={source} userId={userId} projectId={projectId} sourceTaskId={task.task_id} onAccessDenied={onAccessDenied} />;
}

function ScopedProposalPreview({ source, userId, projectId, sourceTaskId, onAccessDenied }: {
  source: NonNullable<ReturnType<typeof getProposalSource>>; userId: string; projectId: string; sourceTaskId: string; onAccessDenied?: (message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const proposal = useProposal({ userId, projectId, sourceTaskId }, open, onAccessDenied);
  return <Dialog open={open} onOpenChange={setOpen}>
    <div className="proposal-entry"><DialogTrigger asChild><button type="button" className="button">创建治理提案</button></DialogTrigger><span>使用报告首项问题生成审批提案</span></div>
    <DialogContent>
      <DialogTitle className="panel-title">治理提案</DialogTitle>
      <DialogDescription className="proposal-description">检查固定内容后，可前往审批中心跟进人工审批和执行状态。</DialogDescription>
      {proposal.phase === "checking" && <p role="status">正在核对已有提案…</p>}
      {proposal.storageLimited && <p className="workspace-alert" role="alert">浏览器存储不可用，本页保留当前意图。刷新或重新登录后请先到审批中心核对记录。</p>}
      {proposal.phase === "uncertain" && <p className="workspace-alert" role="alert">结果待确认。上次请求可能已到达后端，请核对已有记录或沿用原意图重试。</p>}
      {proposal.error && <p className="workspace-alert workspace-alert-error" role="alert">{proposal.error}</p>}
      {proposal.preview ? <ProposalSnapshot preview={proposal.preview} /> : ["ready", "submitting", "uncertain"].includes(proposal.phase) && <section className="proposal-candidate"><h3>报告首项问题</h3><dl className="proposal-facts"><dt>报告仓库</dt><dd>{source.repository}</dd><dt>问题标题</dt><dd>{source.title}</dd></dl><p>后端将核验当前仓库配置与证据，生成固定标题、正文和风险说明。创建后进入人工审批。</p></section>}
      <div className="proposal-controls">
        {["ready", "uncertain", "submitting"].includes(proposal.phase) && <button className="button button-primary" type="button" disabled={proposal.phase === "submitting"} onClick={() => void proposal.submit()}>{proposal.phase === "submitting" ? "创建中…" : proposal.phase === "uncertain" ? "沿用原意图重试" : "确认创建提案"}</button>}
        {proposal.phase !== "submitting" && proposal.phase !== "checking" && <button className="button" type="button" onClick={proposal.refresh}>重新核对已有提案</button>}
      </div>
    </DialogContent>
  </Dialog>;
}
