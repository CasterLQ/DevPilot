"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { ActionPreview } from "@/types/api";

function stateLabel(preview: ActionPreview, expired: boolean) {
  if (expired || preview.execution_state === "expired") return "提案已过期";
  const labels: Record<string, string> = { pending: "等待审批", ready: "审批已批准", rejected: "审批已拒绝", revoked: "审批已撤销", consumed: "审批已使用" };
  return labels[preview.execution_state] ?? `未知提案状态（${preview.execution_state}）`;
}

export function ProposalSnapshot({ preview }: { preview: ActionPreview }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const delay = preview.expires_at * 1000 - Date.now();
    const timer = setTimeout(() => setNow(Date.now()), Math.max(0, Math.min(delay + 1, 2_147_483_647)));
    return () => clearTimeout(timer);
  }, [preview.expires_at]);
  const expired = preview.expires_at * 1000 <= now && ["pending", "ready", "expired"].includes(preview.execution_state);
  const safeIssue = preview.issue_url && /^https?:\/\//i.test(preview.issue_url) ? preview.issue_url : null;
  return <div className="proposal-snapshot">
    <div className="proposal-state"><span className="status-tag status-pending">{stateLabel(preview, expired)}</span><span>审批状态 {preview.approval_status}</span><span>操作状态 {preview.operation_state ?? "尚无记录"}</span></div>
    <h3>固定提案快照</h3>
    <dl className="proposal-facts"><dt>目标仓库</dt><dd>{preview.payload.repository}</dd><dt>标题</dt><dd>{preview.payload.title}</dd><dt>风险</dt><dd>{preview.payload.risk}</dd><dt>到期时间</dt><dd>{new Date(preview.expires_at * 1000).toLocaleString("zh-CN")}</dd><dt>审批版本</dt><dd>{preview.version}</dd><dt>提案版本</dt><dd>{preview.action_version}</dd></dl>
    <section><h4>完整正文</h4><pre className="proposal-body" tabIndex={0} aria-label="提案完整正文">{preview.payload.body}</pre></section>
    <section><h4>证据</h4><ul className="proposal-evidence">{preview.payload.evidence.map((ref, index) => <li key={`${index}:${ref}`}><code>{ref}</code></li>)}</ul></section>
    <dl className="proposal-facts proposal-identifiers"><dt>内容 Hash</dt><dd><code>{preview.content_hash}</code></dd><dt>Action ID</dt><dd><code>{preview.action_id}</code></dd><dt>Approval ID</dt><dd><code>{preview.approval_id}</code></dd><dt>Operation ID</dt><dd><code>{preview.operation_id}</code></dd><dt>治理任务 ID</dt><dd><code>{preview.task_id}</code></dd><dt>源任务 ID</dt><dd><code>{preview.source_task_id ?? "当前角色未提供"}</code></dd><dt>源 Run ID</dt><dd><code>{preview.source_run_id ?? "当前角色未提供"}</code></dd><dt>请求用户</dt><dd>{preview.user_id}</dd></dl>
    {preview.reason_code && <p role="status">{preview.reason_code}</p>}
    {preview.late_cancel && <p className="workspace-alert">取消请求与外部成功并存，请核对实际 Issue 结果。</p>}
    {safeIssue && <p><a className="text-link" href={safeIssue} target="_blank" rel="noreferrer">查看 Issue #{preview.issue_number}</a></p>}
    <div className="proposal-links"><Link className="button button-primary" href="/approvals">前往审批中心</Link><Link className="button" href={`/workspace?${new URLSearchParams({ project: preview.project_id, task: preview.task_id })}`}>查看治理任务</Link></div>
  </div>;
}
