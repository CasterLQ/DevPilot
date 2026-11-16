"use client";

import { useState, type FormEvent } from "react";
import type { InsightFilters } from "@/types/insights";
import { localTimeInput } from "@/services/insight-filters";

export function InsightFiltersBar({ filters, range, prefix, workflow = false, onApply }: { filters: InsightFilters; range: string; prefix: string; workflow?: boolean; onApply: (filters: InsightFilters, range: string) => void }) {
  const [custom, setCustom] = useState(range === "custom");
  const [from, setFrom] = useState(localTimeInput(filters.started_from));
  const [before, setBefore] = useState(localTimeInput(filters.started_before));
  const [workflowId, setWorkflowId] = useState(filters.workflow_id ?? "");
  const [error, setError] = useState<string | null>(null);
  function preset(value: string) {
    setError(null);
    if (value === "custom") { setCustom(true); return; }
    setCustom(false);
    const end = Math.floor(Date.now() / 1000);
    onApply({ ...(value === "0" ? {} : { started_from: Math.max(0, end - Number(value) * 86400), started_before: end }), ...(workflow && workflowId.trim() ? { workflow_id: workflowId.trim() } : {}) }, value);
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next: InsightFilters = { ...(custom ? { started_from: from ? new Date(from).getTime() / 1000 : undefined, started_before: before ? new Date(before).getTime() / 1000 : undefined } : filters) };
    if (workflow) next.workflow_id = workflowId.trim() || undefined;
    if ([next.started_from, next.started_before].some((value) => value !== undefined && (!Number.isFinite(value) || value < 0))) { setError("创建时间无效"); return; }
    if (next.started_from !== undefined && next.started_before !== undefined && next.started_from >= next.started_before) { setError("开始时间必须早于结束时间"); return; }
    setError(null); onApply(next, custom ? "custom" : range);
  }
  return <form className="insights-controls insight-filter-form" onSubmit={submit}>
    <label>任务创建范围<select className="workspace-select" aria-label={`${prefix}时间范围`} value={custom ? "custom" : range} onChange={(event) => preset(event.target.value)}><option value="1">近24小时</option><option value="7">近7天</option><option value="30">近30天</option><option value="0">全部时间</option><option value="custom">自定义时间</option></select></label>
    {custom && <><label>开始时间（本地）<input className="workspace-input" aria-label={`${prefix}开始时间`} type="datetime-local" step="1" value={from} onChange={(event) => setFrom(event.target.value)} /></label><label>结束时间（本地）<input className="workspace-input" aria-label={`${prefix}结束时间`} type="datetime-local" step="1" value={before} onChange={(event) => setBefore(event.target.value)} /></label></>}
    {workflow && <label>工作流<input className="workspace-input" aria-label="观测工作流" maxLength={128} value={workflowId} placeholder="全部工作流" onChange={(event) => setWorkflowId(event.target.value)} /></label>}
    {(workflow || custom) && <button className="button" type="submit">应用筛选</button>}
    <p className="resource-hint">刷新保留所选时间边界；重选快捷范围可更新窗口。</p>
    {error && <p className="workspace-alert" role="alert">{error}</p>}
  </form>;
}
