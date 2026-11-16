"use client";

import { useState } from "react";
import type { InsightBucket, ObservabilitySummary } from "@/types/insights";
import { formatInsightTime } from "@/services/insight-filters";

const number = (value: number | null) => value === null ? "未采集" : value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
type Metric = "tasks" | "tools" | "roles" | "tokens";
const labels: Record<Metric, string> = { tasks: "任务数", tools: "工具终态", roles: "角色终态", tokens: "已上报 Token" };
const metricValue = (bucket: InsightBucket, metric: Metric) => metric === "tasks" ? bucket.coverage.task_count : metric === "tools" ? bucket.terminal_tools.total : metric === "roles" ? bucket.role_executions.total : bucket.usage.reported_total_tokens;

export function AggregateMetrics({ summary }: { summary: ObservabilitySummary }) {
  const tools = summary.terminal_tools;
  return <div className="aggregate-stack" data-testid="aggregate-metrics">
    <div className="insight-metrics aggregate-cards">
      <section className="panel insight-metric"><h2>覆盖任务</h2><strong data-testid="summary-tasks">{number(summary.coverage.task_count)}</strong><p>最新 attempt {number(summary.coverage.attempt_count)} 个</p></section>
      <section className="panel insight-metric"><h2>工具终态事件</h2><strong data-testid="summary-tools">{number(tools.total)}</strong><p>完成 {tools.completed} · 失败 {tools.failed} · 未分类 {tools.unclassified}</p></section>
      <section className="panel insight-metric"><h2>角色终态执行</h2><strong>{number(summary.role_executions.total)}</strong><p>完成 {summary.role_executions.completed} · 失败 {summary.role_executions.failed} · 未分类 {summary.role_executions.unclassified}</p></section>
      <section className="panel insight-metric"><h2>角色上报 Token</h2><strong data-testid="summary-tokens">{number(summary.usage.reported_total_tokens)}</strong><p>{summary.usage.sample_count}/{summary.usage.eligible_count} 条角色终态上报</p></section>
    </div>
    <div className="aggregate-explanations panel"><p>工具来源：明确记录 MCP {tools.attribution.recorded_mcp} · 按名称推断的旧 MCP {tools.attribution.legacy_mcp} · 其他 {tools.attribution.other}。</p><p>供应商请求次数：未采集 · 供应商独立耗时：未采集 · 费用：未采集。角色执行可以包含工具及多次供应商请求。</p><p>上报 Token 仅计 usage.total_tokens；缺失样本不按 0 计算，估算 Token 不计入。各项仅覆盖所选任务的最新 attempt。</p></div>
    <section className="panel aggregate-duration" aria-label="独立耗时统计"><h2 className="panel-title">独立耗时统计</h2><div className="insight-table-scroll"><table className="insight-table"><thead><tr><th>度量</th><th>样本 / 可采集终态</th><th>均值 ms</th><th>最小 ms</th><th>最大 ms</th><th>样本总和 ms</th></tr></thead><tbody>{([
      ["role_execution", "角色执行（含工具）"], ["tool_call", "工具调用"], ["task_wall_clock", "任务创建至终态（含等待/恢复）"],
    ] as const).map(([key, label]) => { const item = summary.durations[key]; return <tr key={key}><th scope="row">{label}</th><td>{item.sample_count}/{item.eligible_count}</td><td>{number(item.mean_ms)}</td><td>{number(item.min_ms)}</td><td>{number(item.max_ms)}</td><td>{item.sum_ms === null && item.sample_count > 0 ? "不可用（总和溢出）" : number(item.sum_ms)}</td></tr>; })}</tbody></table></div><p className="resource-hint">三类时长分别度量，不相加。并行角色时长之和不能当作任务墙钟时间；缺少有效时间对的记录不进入样本。</p></section>
    <InsightTrend trend={summary.trend} />
  </div>;
}

function InsightTrend({ trend }: { trend: ObservabilitySummary["trend"] }) {
  const [metric, setMetric] = useState<Metric>("tasks");
  const buckets = trend.buckets;
  const first = buckets[0]?.started_from ?? 0;
  const last = buckets.at(-1)?.started_before ?? 1;
  const span = Math.max(last - first, Number.MIN_VALUE);
  const max = Math.max(1, ...buckets.map((bucket) => metricValue(bucket, metric) ?? 0));
  const allMissing = buckets.length > 0 && buckets.every((bucket) => metricValue(bucket, metric) === null);
  return <section className="panel aggregate-trend" aria-label="跨任务UTC趋势">
    <div className="resource-action-row"><h2 className="panel-title">任务创建时间趋势 · UTC</h2><label>指标<select className="workspace-select" aria-label="趋势指标" value={metric} onChange={(event) => setMetric(event.target.value as Metric)}>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div>
    <p className="resource-hint">按任务创建时间归桶。UTC纪元对齐，声明桶宽 {number(trend.bucket_seconds)} 秒；末桶可能缩短，空桶保留。事件时间可以在筛选窗口之外。</p>
    {buckets.length === 0 ? <p className="resource-state">所选范围没有任务，暂无趋势</p> : <>
      {allMissing ? <p className="resource-state" role="status">该趋势指标暂无有效采样，可切换任务数、工具或角色指标。桶边界和覆盖仍可查看明细。</p> : <svg className="insight-chart" viewBox="0 0 800 210" role="img" aria-label={`${labels[metric]} · UTC任务创建时间趋势`}>
        <title>{labels[metric]}，{buckets.length} 个UTC桶；精确边界和覆盖见趋势明细</title>
        <line x1="20" x2="780" y1="175" y2="175" stroke="currentColor" opacity="0.3" />
        <text x="20" y="16">{number(max)}</text>
        {buckets.map((bucket) => {
          const value = metricValue(bucket, metric);
          const x = 20 + (bucket.started_from - first) / span * 760;
          const width = Math.max(0.2, (bucket.started_before - bucket.started_from) / span * 760 - 1);
          const height = value === null ? 0 : value / max * 140;
          return value === null ? <g key={bucket.started_from} data-missing="true"><title>{formatInsightTime(bucket.started_from, true)}：未采集</title><line x1={x + width / 2} x2={x + width / 2} y1="169" y2="180" stroke="currentColor" opacity="0.5" /></g> : <rect key={bucket.started_from} x={x} y={175 - Math.max(1, height)} width={width} height={Math.max(1, height)} rx="1" fill="currentColor" opacity={value === 0 ? 0.35 : 0.85}><title>{formatInsightTime(bucket.started_from, true)} 至 {formatInsightTime(bucket.started_before, true)}：{number(value)}</title></rect>;
        })}
        <text x="20" y="202">{formatInsightTime(first, true)}</text><text x="780" y="202" textAnchor="end">{formatInsightTime(last, true)}</text>
      </svg>}
      <p className="insight-chart-range">{formatInsightTime(first, true)} → {formatInsightTime(last, true)}。趋势表可横向滚动查看完整字段。</p>
      <details className="insight-trend-details"><summary>查看趋势明细</summary><div className="insight-table-scroll"><table className="insight-table"><caption>UTC半开区间；Token缺失显示未采集，真实0保留</caption><thead><tr><th>UTC开始（含）</th><th>UTC结束（不含）</th><th>任务 / attempt</th><th>工具终态</th><th>角色终态</th><th>上报 Token</th><th>Token样本 / 分母</th></tr></thead><tbody>{buckets.map((bucket) => <tr key={bucket.started_from}><td>{formatInsightTime(bucket.started_from, true)}</td><td>{formatInsightTime(bucket.started_before, true)}</td><td>{bucket.coverage.task_count}/{bucket.coverage.attempt_count}</td><td>{bucket.terminal_tools.total}</td><td>{bucket.role_executions.total}</td><td>{number(bucket.usage.reported_total_tokens)}</td><td>{bucket.usage.sample_count}/{bucket.usage.eligible_count}</td></tr>)}</tbody></table></div></details>
    </>}
  </section>;
}
