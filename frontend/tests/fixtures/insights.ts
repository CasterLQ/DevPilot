// Synthetic contract data for tests only. Product pages never import this module.
export function metricsFixture() {
  const duration = (measurement: string) => ({ unit: "ms", measurement, sum_ms: null, mean_ms: null, min_ms: null, max_ms: null, sample_count: 0, eligible_count: 0 });
  return {
    coverage: { task_count: 0, attempt_count: 0 },
    terminal_tools: { unit: "terminal_event", total: 0, completed: 0, failed: 0, unclassified: 0, attribution: { recorded_mcp: 0, legacy_mcp: 0, other: 0 } },
    role_executions: { unit: "terminal_event", total: 0, completed: 0, failed: 0, unclassified: 0 },
    usage: { reported_total_tokens: null as number | null, sample_count: 0, eligible_count: 0, coverage_unit: "role_terminal_event" },
    durations: { role_execution: duration("agent_run_including_tools"), tool_call: duration("tool_invocation"), task_wall_clock: duration("logical_task_created_to_terminal_event"), provider_request: null },
  };
}
export function metadataFixture(url = "/?project_id=p1") {
  const params = new URL(url, "https://app.test").searchParams;
  return { project_id: params.get("project_id") ?? "p1", generated_at: 1794000000, time_basis: "task_started_at", window: { started_from: params.has("started_from") ? Number(params.get("started_from")) : null, started_before: params.has("started_before") ? Number(params.get("started_before")) : null } };
}
export function dashboardFixture(url?: string) {
  return { ...metadataFixture(url), task_counts: { total: 9, by_lifecycle: { completed: 2, failed: 2, running: 5 } }, recent_tasks: [], pending_approvals: { count: 3, state: "pending", scope: "own", time_basis: "current_all_time" } };
}
export function summaryFixture(url?: string) {
  return { ...metadataFixture(url), ...metricsFixture(), workflow_id: new URL(url ?? "/", "https://app.test").searchParams.get("workflow_id"), provider_request_count: null, cost: null, trend: { time_basis: "task_started_at", alignment: "unix_epoch_utc", bucket_seconds: 3600, buckets: [] as ReturnType<typeof bucketFixture>[] } };
}
export function bucketFixture(start: number, end: number) { return { ...metricsFixture(), started_from: start, started_before: end }; }
