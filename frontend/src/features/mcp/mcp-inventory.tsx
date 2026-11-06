"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, PlugZap, Search, Server, ShieldCheck } from "lucide-react";
import { checkMcpServer, discoverMcpTools } from "@/services/mcp";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import type { McpCheck, McpDiscovery, McpServer } from "@/types/mcp";
import { ApiError } from "@/types/api";
import { mcpErrorMessage, mcpTime } from "./mcp-display";

function checkLabel(status?: string) {
  if (status === "ok") return "协议发现通过";
  if (status === "timeout") return "连接超时";
  if (status === "unavailable") return "连接不可用";
  return status ? `未知检查状态（${status}）` : "尚未检查";
}

type Operation = { kind: "discover" | "check"; controller: AbortController };

export function McpInventory({ server, userId, projectId, canCheck, onAccessError }: {
  server: McpServer; userId: string; projectId: string; canCheck: boolean; onAccessError: (error: unknown) => void;
}) {
  const client = useQueryClient();
  const active = useRef(true);
  const pending = useRef<AbortController | null>(null);
  const [discovery, setDiscovery] = useState<McpDiscovery | null>(null);
  const [check, setCheck] = useState<McpCheck | null>(null);
  useEffect(() => {
    active.current = true;
    return () => { active.current = false; pending.current?.abort(); };
  }, []);

  const operation = useMutation({
    retry: false,
    mutationFn: async ({ kind, controller }: Operation) => {
      const unregister = useWorkspaceStore.getState().registerStream(controller);
      try {
        if (kind === "discover") {
          const result = await discoverMcpTools(projectId, controller.signal);
          return { check: result.check, discovery: result };
        }
        return { check: await checkMcpServer(projectId, controller.signal), discovery: null };
      } finally { unregister(); }
    },
    onSuccess: (result, input) => {
      if (!active.current || input.controller.signal.aborted) return;
      setCheck(result.check);
      if (input.kind === "discover") setDiscovery(result.discovery);
      if (result.check.status !== "ok") setDiscovery(null);
    },
    onError: (error, input) => {
      if (!active.current || input.controller.signal.aborted) return;
      setDiscovery(null);
      setCheck(null);
      onAccessError(error);
    },
    onSettled: async (_result, error, input) => {
      if (pending.current === input.controller) pending.current = null;
      if (error instanceof ApiError && [401, 403, 404, 409].includes(error.status)) return;
      if (active.current && !input.controller.signal.aborted) await client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "mcp", "servers") });
    },
  });

  function run(kind: Operation["kind"]) {
    if (pending.current || operation.isPending || (kind === "check" && !canCheck)) return;
    const controller = new AbortController();
    pending.current = controller;
    operation.mutate({ kind, controller });
  }

  const previous = server.last_check;
  const latestCheck = check && (!previous || check.checked_at >= previous.checked_at) ? check : previous;
  const operationError = operation.isError && !operation.variables.controller.signal.aborted;
  return <>
    <section className="panel mcp-server-panel" aria-label="受信任服务器">
      <div className="mcp-server-heading"><div className="mcp-server-icon"><Server size={24} /></div><div className="mcp-server-copy"><p className="panel-overline">{server.server_id}</p><h2 className="panel-title">{server.name}</h2><p className="mcp-meta"><ShieldCheck size={14} />内置 · 只读 · {server.transport}</p></div><span className={`status-tag ${latestCheck?.status === "ok" ? "" : "status-pending"}`}>{checkLabel(latestCheck?.status)}</span></div>
      <div className="mcp-server-facts"><div><span>GitHub 仓库配置</span><strong>{server.repository_configured ? "已配置" : "未配置"}</strong></div><div><span>本人最近检查</span><strong>{latestCheck ? mcpTime(latestCheck.checked_at) : "尚无检查记录"}</strong></div><div><span>发现耗时</span><strong>{latestCheck ? `${latestCheck.duration_ms} ms` : "—"}</strong></div><div><span>发现工具数</span><strong>{latestCheck?.tool_count ?? "—"}</strong></div></div>
      {latestCheck?.error_code && <p className="mcp-error-code">{latestCheck.error_code}</p>}
      <div className="mcp-operation-row"><button className="button button-primary" type="button" disabled={operation.isPending} onClick={() => run("discover")}><Search size={14} />{operation.isPending && operation.variables.kind === "discover" ? "发现中…" : "发现工具"}</button>{canCheck && <button className="button" type="button" disabled={operation.isPending} onClick={() => run("check")}><PlugZap size={15} />{operation.isPending && operation.variables.kind === "check" ? "检查中…" : "检查连接"}</button>}</div>
      <p className="mcp-note">点击后检查连接并发现工具。协议发现结果与配置可用情况供参考，实际工具调用结果见下方历史。</p>
      {operationError && <p className="workspace-alert workspace-alert-error" role="alert">{mcpErrorMessage(operation.error)}</p>}
    </section>
    <section aria-label="工具目录" className="mcp-tools-section"><div className="mcp-section-heading"><h2 className="panel-title">工具目录</h2><span className="tiny-label">{discovery ? `${discovery.tools.length} 个只读工具 · ${mcpTime(discovery.check.checked_at)}` : "等待发现"}</span></div>
      {!discovery ? <div className="panel mcp-empty"><Search size={22} /><p>点击“发现工具”读取当前工具与参数说明</p></div> : <div className="mcp-tool-grid">{discovery.tools.map((tool) => <article className="panel mcp-tool-card" key={tool.name}><div className="mcp-tool-heading"><h3>{tool.name}</h3><span className={`status-tag ${tool.configured_available ? "" : "status-pending"}`}>{tool.configured_available ? "配置可用" : "仓库未配置"}</span></div><p>{tool.description}</p><div className="mcp-meta"><CheckCircle2 size={13} />只读</div><details><summary>查看参数 Schema</summary><pre className="mcp-schema">{JSON.stringify(tool.input_schema, null, 2)}</pre></details></article>)}</div>}
    </section>
  </>;
}
