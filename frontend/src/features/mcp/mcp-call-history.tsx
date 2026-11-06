"use client";

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { listMcpCalls } from "@/services/mcp";
import { scopedQueryKey } from "@/stores/workspace-store";
import { MCP_TOOL_NAMES, type McpToolName } from "@/types/mcp";
import { mcpErrorMessage, mcpTime } from "./mcp-display";

export function McpCallHistory({ userId, projectId, onAccessError }: { userId: string; projectId: string; onAccessError: (error: unknown) => void }) {
  const [draftTask, setDraftTask] = useState("");
  const [draftTool, setDraftTool] = useState<McpToolName | "">("");
  const [filters, setFilters] = useState<{ task_id?: string; tool?: McpToolName }>({});
  const [offset, setOffset] = useState(0);
  const history = useQuery({
    queryKey: scopedQueryKey(userId, projectId, "mcp", "calls", filters.tool ?? "", filters.task_id ?? "", offset),
    retry: false, refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => {
      try { return await listMcpCalls(projectId, { ...filters, limit: 20, offset }, signal); }
      catch (error) { onAccessError(error); throw error; }
    },
  });
  const page = !history.isError ? history.data : undefined;
  return <section className="panel mcp-history" aria-label="本人调用历史">
    <div className="mcp-section-heading"><div><h2 className="panel-title">本人调用历史</h2><p className="mcp-note">当前项目已持久化的完成与失败事件，按调用时间倒序排列</p></div><span className="tiny-label">{page ? `共 ${page.total} 条终态调用` : "—"}</span></div>
    <form className="mcp-filter-row" onSubmit={(event) => { event.preventDefault(); setOffset(0); setFilters({ tool: draftTool || undefined, task_id: draftTask.trim() || undefined }); }}>
      <label>工具<select className="workspace-select" aria-label="按工具筛选" value={draftTool} onChange={(event) => setDraftTool(event.target.value as McpToolName | "")}><option value="">全部工具</option>{MCP_TOOL_NAMES.map((tool) => <option value={tool} key={tool}>{tool}</option>)}</select></label>
      <label>任务<input className="workspace-input" aria-label="按任务 ID 筛选" maxLength={128} value={draftTask} placeholder="输入任务 ID" onChange={(event) => setDraftTask(event.target.value)} /></label>
      <button className="button" type="submit">应用筛选</button>
    </form>
    {history.isPending && <p role="status" className="mcp-empty">正在读取调用历史…</p>}
    {history.isError && <div className="workspace-alert workspace-alert-error" role="alert">{mcpErrorMessage(history.error)}<button className="text-link" type="button" onClick={() => void history.refetch()}>重试历史</button></div>}
    {page && <>
      {page.items.length === 0 ? <p className="mcp-empty">本页没有终态调用记录</p> : <div className="mcp-table-scroll"><table className="mcp-calls-table"><thead><tr><th>工具 / 来源</th><th>任务 / 尝试</th><th>时间</th><th>结果</th><th>耗时</th></tr></thead><tbody>{page.items.map((call) => <tr key={call.event_id}><td><strong>{call.tool}</strong><span className="mcp-cell-meta">{call.attribution === "legacy_tool_name" ? "来源推断" : call.attribution === "recorded_mcp" ? "MCP 记录" : `未知来源（${call.attribution}）`}</span></td><td><Link className="text-link" href={`/workspace?${new URLSearchParams({ project: projectId, task: call.task_id })}`}>{call.task_id}</Link><span className="mcp-cell-meta">第 {call.attempt_no} 次尝试 · {call.run_id}</span></td><td>{mcpTime(call.timestamp)}</td><td><span className={`status-tag ${call.status === "succeeded" ? "" : "status-pending"}`}>{call.status === "succeeded" ? "成功" : call.status === "failed" ? "失败" : `未知状态（${call.status}）`}</span></td><td>{call.duration_ms === null ? "—" : `${call.duration_ms} ms`}</td></tr>)}</tbody></table></div>}
      <div className="mcp-pagination"><button className="button" type="button" disabled={offset === 0 || history.isFetching} onClick={() => setOffset(Math.max(0, offset - page.limit))}>上一页</button><span>第 {Math.floor(offset / page.limit) + 1} 页</span><button className="button" type="button" disabled={offset + page.limit >= page.total || history.isFetching} onClick={() => setOffset(offset + page.limit)}>下一页</button></div>
    </>}
  </section>;
}
