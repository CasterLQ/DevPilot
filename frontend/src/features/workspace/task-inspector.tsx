"use client";

import { useState } from "react";
import type { TaskEvent, TaskView } from "@/types/api";
import { getTaskPresentation } from "@/services/task-state";

const tabs = ["Plan", "Agents", "Tools", "Sources", "Context", "Trace"] as const;
function Json({ value }: { value: unknown }) { return <pre className="inspector-json">{JSON.stringify(value, null, 2)}</pre>; }

export function TaskInspector({ task, events, taskId }: { task?: TaskView; events: TaskEvent[]; taskId?: string }) {
  const [tab, setTab] = useState<typeof tabs[number]>("Trace");
  const toolEvents = events.filter((event) => event.event_type.startsWith("tool_"));
  const agentEvents = events.filter((event) => /^(model|agent)_/.test(event.event_type));
  const contextEvents = events.filter((event) => event.event_type.startsWith("context_") || event.stage === "Context");
  const sources = [...new Set(events.flatMap((event) => event.source_refs ?? []).filter((ref): ref is string => typeof ref === "string"))];
  const showEvents = (items: TaskEvent[]) => items.length ? <ol className="event-list">{items.map((event) => <li className="event-item" key={event.event_id}>
    <span className={`event-icon ${event.status === "failed" ? "event-failed" : event.status === "succeeded" ? "event-done" : ""}`}>{event.sequence ?? "·"}</span>
    <div className="event-body"><strong className="event-name">{event.stage || event.event_type}</strong><span className="event-meta">{event.event_type} · {event.status ?? "状态未提供"} · attempt {event.attempt_no ?? event.attempt ?? "未提供"}</span>
      <time className="event-meta">{new Date(event.timestamp).toLocaleString("zh-CN")}{typeof event.duration_ms === "number" ? ` · ${event.duration_ms} ms` : ""}</time>
      {event.actor && <span className="event-summary">actor: {JSON.stringify(event.actor)}</span>}
      {event.summary && <Json value={event.summary} />}
      {event.usage && Object.keys(event.usage).length > 0 ? <Json value={{ usage: event.usage }} /> : <span className="event-meta">usage 未采集</span>}
    </div></li>)}</ol> : <p className="inspector-empty">后端尚无此类数据。</p>;
  return <aside className="workspace-inspector panel" aria-label="任务检查器">
    <div className="workspace-side-heading">任务检查器</div><div className="inspector-id"><span className="tiny-label">TASK ID</span><code data-testid="active-task-id">{taskId ?? task?.task_id ?? "尚未提交"}</code></div>
    {task && <section className="inspector-section"><div className="result-status" data-testid="task-state">{getTaskPresentation(task).label}</div><p className="inspector-empty">业务完成：{getTaskPresentation(task).isBusinessSuccess ? "是" : "否"} · 原生状态：{task.native_status ?? "未提供"}</p>{task.reason_code && <p className="inspector-empty">原因：{task.reason_code}</p>}{task.operation_state && <p className="inspector-empty">外部操作：{task.operation_state}</p>}{task.late_cancel && <p className="workspace-alert">取消前操作已完成，请核对已有结果。</p>}</section>}
    {task?.event_coverage === "gap" && <p className="workspace-alert">执行轨迹存在缺口，请结合任务状态与已发布报告核对。</p>}
    <div className="inspector-tabs" role="tablist" aria-label="执行数据面板">{tabs.map((name, index) => <button type="button" role="tab" aria-selected={tab === name} tabIndex={tab === name ? 0 : -1} aria-controls={`inspector-${name}`} id={`inspector-tab-${name}`} key={name} onClick={() => setTab(name)} onKeyDown={(event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault(); const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      setTab(tabs[next]); document.getElementById(`inspector-tab-${tabs[next]}`)?.focus();
    }}>{name}</button>)}</div>
    <section role="tabpanel" id={`inspector-${tab}`} aria-labelledby={`inspector-tab-${tab}`} className="inspector-section">
      {tab === "Trace" && <>{showEvents(events)}{task?.content?.observability_trace !== undefined && <Json value={{ observability_trace: task.content.observability_trace }} />}</>}
      {tab === "Tools" && showEvents(toolEvents)}
      {tab === "Agents" && showEvents(agentEvents)}
      {tab === "Context" && <>{showEvents(contextEvents)}{task?.content?.context_manifest !== undefined && <Json value={task.content.context_manifest} />}{task?.content?.model_routing !== undefined && <Json value={{ model_routing: task.content.model_routing }} />}{task?.content?.checkpoint_recovery !== undefined && <Json value={{ checkpoint_recovery: task.content.checkpoint_recovery }} />}</>}
      {tab === "Plan" && (task?.content?.plan !== undefined ? <Json value={task.content.plan} /> : showEvents(events.filter((event) => /plan/.test(event.event_type))))}
      {tab === "Sources" && <>{sources.length ? sources.map((source) => <div className="source-row" key={source}>{source}</div>) : <p className="inspector-empty">后端尚未返回来源引用。</p>}{Array.isArray(task?.content?.documents) && task.content.documents.map((document, index) => <Json key={index} value={document} />)}</>}
    </section>
    <p className="inspector-footnote">只展示后端公开的计划、来源和执行摘要。最终业务状态以任务查询为准。</p>
  </aside>;
}
