"use client";

import { Fragment, useState } from "react";
import { Activity } from "lucide-react";
import { SafeMarkdown } from "./safe-markdown";
import { reportMarkdown } from "./report";
import { getTaskPresentation } from "@/services/task-state";
import type { WorkspaceTurn } from "@/hooks/use-task-stream";
import { ProposalPreview } from "./proposal-preview";
import { SecurityAuditBanner } from "./runtime-cards";

function ResultActions({ text, id }: { text: string; id: string }) {
  const [feedback, setFeedback] = useState("");
  return <div className="result-actions"><button type="button" className="text-link" onClick={async () => {
    try { await navigator.clipboard.writeText(text); setFeedback("已复制"); } catch { setFeedback("复制失败，请手动选择文本"); }
  }}>复制报告</button><button type="button" className="text-link" onClick={() => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = `devpilot-${id.replace(/[^a-zA-Z0-9_-]/g, "_")}.md`; link.click(); URL.revokeObjectURL(url);
  }}>导出 Markdown</button><span role="status">{feedback}</span></div>;
}

export function ChatThread({ turns, proposalScope, onProposalAccessDenied, streamingText, streamingTaskId }: { turns: WorkspaceTurn[]; proposalScope?: { userId: string; projectId: string; canPropose: boolean }; onProposalAccessDenied?: (message: string) => void; streamingText?: string; streamingTaskId?: string }) {
  const showDraftOnTurn = (turn: WorkspaceTurn, index: number) =>
    Boolean(streamingText) && !turn.task?.content && (turn.pending || (streamingTaskId ? turn.id === streamingTaskId : index === turns.length - 1));
  return <div className="message-list" aria-label="对话记录" aria-live="polite">
    {!turns.length && <div className="chat-empty"><div className="empty-mark"><Activity size={22} /></div><p className="eyebrow">YOUR NEXT DEVELOPMENT TASK</p><h2>从一个研发问题开始</h2><p>说明你想解决的问题，DevPilot 会结合仓库与项目资料进行分析。</p><div className="workspace-guide"><article><strong>描述目标</strong><span>选择下方示例，补充范围和约束。</span></article><article><strong>查看过程</strong><span>在执行轨迹中跟随 Agent 与工具调用。</span></article><article><strong>核对结果</strong><span>检查证据与来源，再决定下一步行动。</span></article></div></div>}
    {turns.map((turn, index) => <Fragment key={turn.id}>
      {turn.prompt && <article className="message-row message-user"><span className="message-avatar">你</span><div className="message-content"><span className="message-author">你</span><p className="user-prompt">{turn.prompt}</p></div></article>}
      {!turn.prompt && turn.task && <p className="inspector-empty">原始输入暂不可用</p>}
      {turn.task && <article className="message-row message-assistant"><span className="message-avatar">DP</span><div className="message-content"><span className="message-author">DevPilot · {getTaskPresentation(turn.task).label}</span>
        {turn.task.content ? <><SecurityAuditBanner content={turn.task.content} /><SafeMarkdown text={reportMarkdown(turn.task.content)} /><ResultActions text={reportMarkdown(turn.task.content)} id={turn.task.task_id} /><details><summary>查看结构化结果</summary><pre className="report-text">{JSON.stringify(turn.task.content, null, 2)}</pre></details>{proposalScope?.canPropose && <ProposalPreview task={turn.task} userId={proposalScope.userId} projectId={proposalScope.projectId} onAccessDenied={onProposalAccessDenied} />}</> : showDraftOnTurn(turn, index) ? <div data-testid="streaming-draft"><SafeMarkdown text={streamingText!} /><p className="inspector-empty">实时流式生成中…</p></div> : <p className="inspector-empty">后端尚无最终报告。状态：{getTaskPresentation(turn.task).label}</p>}
      </div></article>}
      {!turn.task && showDraftOnTurn(turn, index) && <article className="message-row message-assistant" data-testid="streaming-draft"><span className="message-avatar">DP</span><div className="message-content"><span className="message-author">DevPilot · 实时生成中…</span><SafeMarkdown text={streamingText!} /></div></article>}
    </Fragment>)}
  </div>;
}
