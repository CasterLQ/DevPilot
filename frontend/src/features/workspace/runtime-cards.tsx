"use client";

import { AlertTriangle, Cpu, GitBranch, ShieldAlert, Workflow } from "lucide-react";

type SecurityFinding = {
  source_id?: string;
  category?: string;
  severity?: string;
  pattern_name?: string;
  matched_excerpt?: string;
};

type SecurityAudit = {
  prompt_injection_detected?: boolean;
  finding_count?: number;
  findings?: SecurityFinding[];
};

type ModelRouting = {
  total_calls?: number;
  tiers?: Record<string, number>;
  retries_total?: number;
  fallback_count?: number;
  avg_ttft_ms?: number;
  max_ttft_ms?: number;
};

type CheckpointRecovery = {
  resumed?: boolean;
  source_execution_id?: string | null;
  from_step?: string | null;
  skipped_steps?: string[];
};

type TraceSpan = {
  name?: string;
  kind?: string;
  status?: string;
  duration_ms?: number;
};

type ObservabilityTrace = {
  app_trace_id?: string;
  otel_trace_id?: string;
  exporter?: string;
  span_count?: number;
  span_kinds?: Record<string, number>;
  total_duration_ms?: number;
  spans?: TraceSpan[];
};

const CATEGORY_LABELS: Record<string, string> = {
  instruction_override: "指令覆盖",
  privilege_hijack: "越权/自动批准",
  delimiter_breakout: "定界符逃逸",
  secret_exfiltration: "密钥窃取",
};

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

export function SecurityAuditBanner({ content, compact = false }: { content?: Record<string, unknown> | null; compact?: boolean }) {
  const audit = asRecord(content?.security_audit) as SecurityAudit | null;
  if (!audit?.prompt_injection_detected) return null;
  const findings = Array.isArray(audit.findings) ? audit.findings : [];
  const count = typeof audit.finding_count === "number" ? audit.finding_count : findings.length;
  const categories = [...new Set(findings.map((f) => f.category).filter((c): c is string => Boolean(c)))];

  return (
    <section
      className={`security-audit-banner${compact ? " security-audit-compact" : ""}`}
      role="alert"
      data-testid="security-audit-banner"
    >
      <div className="security-audit-head">
        <ShieldAlert size={16} aria-hidden="true" />
        <strong>检测到间接提示词注入风险（{count} 处已隔离脱敏）</strong>
      </div>
      {categories.length > 0 && (
        <div className="runtime-chip-row">
          {categories.map((cat) => (
            <span key={cat} className="runtime-chip runtime-chip-danger">
              {CATEGORY_LABELS[cat] ?? cat}
            </span>
          ))}
        </div>
      )}
      {findings.length > 0 && (
        <details className="security-audit-details">
          <summary>查看拦截来源与脱敏片段（{findings.length}）</summary>
          <ul className="security-finding-list">
            {findings.map((item, index) => (
              <li key={`${item.source_id ?? "src"}-${item.pattern_name ?? index}-${index}`}>
                <code>{item.source_id ?? "unknown"}</code> · <span>{CATEGORY_LABELS[item.category ?? ""] ?? item.category ?? "injection"}</span>
                {item.matched_excerpt && <p>{item.matched_excerpt}</p>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

export function RuntimeTelemetryCards({ content }: { content?: Record<string, unknown> | null }) {
  const routing = asRecord(content?.model_routing) as ModelRouting | null;
  const checkpoint = asRecord(content?.checkpoint_recovery) as CheckpointRecovery | null;
  if (!routing && !checkpoint) return null;

  const tiers = routing?.tiers && typeof routing.tiers === "object" ? Object.entries(routing.tiers) : [];
  const skipped = Array.isArray(checkpoint?.skipped_steps) ? checkpoint.skipped_steps : [];

  return (
    <div className="runtime-cards-grid" data-testid="runtime-summary-cards">
      {routing && (
        <section className="runtime-card" data-testid="model-routing-card">
          <header className="runtime-card-head">
            <Cpu size={14} aria-hidden="true" />
            <strong>多模型分层路由</strong>
            <span className="runtime-card-metric">{routing.total_calls ?? 0} 次调用</span>
          </header>
          <div className="runtime-chip-row">
            {tiers.map(([tier, num]) => (
              <span
                key={tier}
                className={`runtime-chip ${tier === "fallback" ? "runtime-chip-warn" : tier === "fast" ? "runtime-chip-accent" : "runtime-chip-purple"}`}
              >
                {tier}: {num}
              </span>
            ))}
            {typeof routing.avg_ttft_ms === "number" && (
              <span className="runtime-chip">TTFT {routing.avg_ttft_ms.toFixed(1)} ms</span>
            )}
            {(routing.retries_total ?? 0) > 0 && (
              <span className="runtime-chip runtime-chip-warn">重试 {routing.retries_total}</span>
            )}
            {(routing.fallback_count ?? 0) > 0 && (
              <span className="runtime-chip runtime-chip-warn">
                <AlertTriangle size={11} aria-hidden="true" /> 容灾降级 {routing.fallback_count}
              </span>
            )}
          </div>
        </section>
      )}

      {checkpoint && (
        <section className="runtime-card" data-testid="checkpoint-recovery-card">
          <header className="runtime-card-head">
            <GitBranch size={14} aria-hidden="true" />
            <strong>步骤级检查点</strong>
            <span className={`runtime-chip ${checkpoint.resumed ? "runtime-chip-accent" : ""}`}>
              {checkpoint.resumed ? "断点续跑生效" : "全新执行"}
            </span>
          </header>
          {checkpoint.resumed ? (
            <div className="runtime-card-body">
              <p className="runtime-card-note">
                从 <code>{checkpoint.from_step ?? "checkpoint"}</code> 恢复
                {checkpoint.source_execution_id ? <>（源执行 <code>{checkpoint.source_execution_id.slice(0, 18)}</code>）</> : null}
              </p>
              {skipped.length > 0 && (
                <div className="runtime-chip-row">
                  <span className="runtime-card-label">已跳过：</span>
                  {skipped.map((step) => (
                    <span key={step} className="runtime-chip runtime-chip-accent">{step}</span>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <p className="runtime-card-note">已按阶段保存检查点，故障重试时可复用已完成步骤。</p>
          )}
        </section>
      )}
    </div>
  );
}

export function SpanWaterfall({ content }: { content?: Record<string, unknown> | null }) {
  const trace = asRecord(content?.observability_trace) as ObservabilityTrace | null;
  if (!trace) return null;
  const spans = Array.isArray(trace.spans) ? trace.spans : [];
  const kinds = trace.span_kinds && typeof trace.span_kinds === "object" ? Object.entries(trace.span_kinds) : [];
  const maxDuration = Math.max(1, ...spans.map((s) => (typeof s.duration_ms === "number" ? s.duration_ms : 0)));

  return (
    <section className="runtime-card span-waterfall" data-testid="span-waterfall">
      <header className="runtime-card-head">
        <Workflow size={14} aria-hidden="true" />
        <strong>OpenInference 链路瀑布图</strong>
        <span className="runtime-card-metric">
          {trace.span_count ?? spans.length} spans · {typeof trace.total_duration_ms === "number" ? `${trace.total_duration_ms.toFixed(1)} ms` : "--"}
        </span>
      </header>
      <div className="runtime-chip-row">
        {trace.otel_trace_id && (
          <code className="runtime-trace-id" title={trace.otel_trace_id}>
            trace {trace.otel_trace_id.slice(0, 12)}…
          </code>
        )}
        {trace.exporter && <span className="runtime-chip">{trace.exporter}</span>}
        {kinds.map(([kind, count]) => (
          <span key={kind} className={`runtime-chip span-kind-${kind.toLowerCase()}`}>
            {kind}: {count}
          </span>
        ))}
      </div>
      {spans.length > 0 && (
        <ol className="waterfall-list" aria-label="Span 耗时分布">
          {spans.map((span, index) => {
            const duration = typeof span.duration_ms === "number" ? span.duration_ms : 0;
            const widthPct = Math.max(4, Math.min(100, Math.round((duration / maxDuration) * 100)));
            const kindClass = `span-kind-${String(span.kind ?? "internal").toLowerCase()}`;
            const isError = span.status === "ERROR";
            return (
              <li key={`${span.name ?? "span"}-${index}`} className="waterfall-row">
                <div className="waterfall-meta">
                  <span className={`runtime-chip ${kindClass}`}>{span.kind ?? "SPAN"}</span>
                  <span className="waterfall-name">{span.name ?? "unnamed"}</span>
                  {isError && <span className="runtime-chip runtime-chip-danger">ERROR</span>}
                  <span className="waterfall-ms">{duration.toFixed(1)} ms</span>
                </div>
                <div className="waterfall-track" aria-hidden="true">
                  <div
                    className={`waterfall-bar ${kindClass}${isError ? " waterfall-bar-error" : ""}`}
                    style={{ width: `${widthPct}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ol>
      )}
      <details className="security-audit-details">
        <summary>查看原始 Trace JSON</summary>
        <pre className="inspector-json">{JSON.stringify(trace, null, 2)}</pre>
      </details>
    </section>
  );
}
