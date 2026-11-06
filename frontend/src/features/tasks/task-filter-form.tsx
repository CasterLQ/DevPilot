"use client";

import { useState, type FormEvent } from "react";
import { taskFiltersFromDraft, taskLifecycles, type TaskFilterDraft } from "@/services/task-filters";
import type { TaskFilters } from "@/types/api";

export function TaskFilterForm({ initial, onApply }: { initial: TaskFilterDraft; onApply: (filters: TaskFilters) => void }) {
  const [draft, setDraft] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = taskFiltersFromDraft(draft);
    setError(result.error);
    if (!result.error) onApply(result.filters);
  }
  function clear() {
    setDraft({ q: "", lifecycle: "", workflow_id: "", from: "", before: "" });
    setError(null);
    onApply({ limit: 20, offset: 0 });
  }
  return <form className="task-filters" onSubmit={submit} noValidate>
    <label>搜索任务<input className="workspace-input" aria-label="搜索任务" maxLength={200} placeholder="任务 ID 或摘要" value={draft.q} onChange={(event) => setDraft({ ...draft, q: event.target.value })} /></label>
    <label>任务状态<select className="workspace-select" aria-label="任务状态" value={draft.lifecycle} onChange={(event) => setDraft({ ...draft, lifecycle: event.target.value })}>
      <option value="">全部状态</option>{Object.entries(taskLifecycles).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </select></label>
    <label>工作流<select className="workspace-select" aria-label="工作流" value={draft.workflow_id} onChange={(event) => setDraft({ ...draft, workflow_id: event.target.value })}>
      <option value="">全部工作流</option><option value="devpilot-analysis">研发分析</option><option value="devpilot-publish-issue">治理发布</option>
      {draft.workflow_id && !["devpilot-analysis", "devpilot-publish-issue"].includes(draft.workflow_id) && <option value={draft.workflow_id}>{draft.workflow_id}</option>}
    </select></label>
    <label>创建时间起点<input className="workspace-input" aria-label="创建时间起点" type="datetime-local" step="0.001" value={draft.from} onChange={(event) => setDraft({ ...draft, from: event.target.value })} /></label>
    <label>创建时间终点<input className="workspace-input" aria-label="创建时间终点" type="datetime-local" step="0.001" value={draft.before} onChange={(event) => setDraft({ ...draft, before: event.target.value })} /></label>
    <div className="task-filter-actions"><button className="button button-primary" type="submit">应用筛选</button><button className="button" type="button" onClick={clear}>清除筛选</button></div>
    <p className="task-filter-help">日期使用本地时区，包含起点，排除终点。</p>
    {error && <p className="workspace-alert workspace-alert-error" role="alert">{error}</p>}
  </form>;
}
