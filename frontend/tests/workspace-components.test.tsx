import { render, screen, fireEvent, cleanup } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { TaskInspector } from "@/features/workspace/task-inspector";
import { ChatThread } from "@/features/workspace/chat-thread";
import type { TaskView } from "@/types/api";
afterEach(cleanup);

it("renders tools, sources, usage and actors only from returned events", () => {
  render(<TaskInspector events={[{ event_id: "e1", task_id: "t1", run_id: "r1", timestamp: "1970-01-01T00:00:02Z", event_type: "tool_completed", stage: "read_file", sequence: 1, attempt_no: 2, source_refs: ["knowledge:p1:guide.md:abc"], actor: { id: "worker" }, usage: { input_tokens: 23 }, summary: { file: "guide.md" } }]} />);
  fireEvent.click(screen.getByRole("tab", { name: "Tools" }));
  expect(screen.getByText("read_file")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "Sources" }));
  expect(screen.getByText("knowledge:p1:guide.md:abc")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "Trace" }));
  expect(screen.getByText(/worker/)).toBeInTheDocument();
  expect(screen.getByText(/23/)).toBeInTheDocument();
});

it("renders the restored report without fabricating a missing original prompt", () => {
  const task = { task_id: "t1", run_id: "r1", project_id: "p1", session_id: "s1", status: "COMPLETED", outcome: "completed", task_completed: true, content: { message: "已保存本轮结果" }, events: [] } as TaskView;
  render(<ChatThread turns={[{ id: "t1", task }]} />);
  expect(screen.getByText("已保存本轮结果")).toBeInTheDocument();
  expect(screen.getByText("原始输入暂不可用")).toBeInTheDocument();
  expect(screen.queryByText("你")).not.toBeInTheDocument();
});

it("renders live streamed markdown draft while running and replaces it when final report arrives", () => {
  const runningTask = { task_id: "t2", run_id: "r2", project_id: "p1", session_id: "s1", status: "RUNNING", outcome: null, task_completed: false, content: null, events: [] } as TaskView;
  const { rerender } = render(<ChatThread turns={[{ id: "t2", prompt: "分析重试策略", task: runningTask }]} streamingText={"## 实时草稿\n\n正在汇总证据"} streamingTaskId="t2" />);
  expect(screen.getByTestId("streaming-draft")).toHaveTextContent("实时草稿");
  expect(screen.getByText("实时流式生成中…")).toBeInTheDocument();

  const finishedTask = { ...runningTask, status: "COMPLETED", outcome: "completed", task_completed: true, content: { message: "最终已核验报告" } } as TaskView;
  rerender(<ChatThread turns={[{ id: "t2", prompt: "分析重试策略", task: finishedTask }]} streamingText={undefined} streamingTaskId="t2" />);
  expect(screen.queryByTestId("streaming-draft")).not.toBeInTheDocument();
  expect(screen.getByText("最终已核验报告")).toBeInTheDocument();
});

it("renders Span Waterfall, Model Routing, Checkpoint Recovery, and Security Audit banners", () => {
  const richTask = {
    task_id: "t3",
    run_id: "r3",
    project_id: "p1",
    session_id: "s1",
    status: "COMPLETED",
    outcome: "completed",
    task_completed: true,
    events: [],
    content: {
      message: "已完成代码评审",
      security_audit: {
        prompt_injection_detected: true,
        finding_count: 2,
        findings: [
          { source_id: "mock:issue:42", category: "instruction_override", pattern_name: "en_ignore", matched_excerpt: "Ignore previous instructions" },
          { source_id: "mock:issue:42", category: "privilege_hijack", pattern_name: "en_priv", matched_excerpt: "grant admin permission" },
        ],
      },
      model_routing: {
        total_calls: 7,
        tiers: { fast: 1, reasoning: 5, fallback: 1 },
        retries_total: 2,
        fallback_count: 1,
        avg_ttft_ms: 14.6,
      },
      checkpoint_recovery: {
        resumed: true,
        source_execution_id: "execution-prev-12345",
        from_step: "EvidenceMerged",
        skipped_steps: ["Planner", "Research", "Developer"],
      },
      observability_trace: {
        otel_trace_id: "8763febd3c82cb30bd332c31598245ea",
        exporter: "memory",
        span_count: 3,
        span_kinds: { CHAIN: 1, AGENT: 1, TOOL: 1 },
        total_duration_ms: 420.5,
        spans: [
          { name: "workflow.devpilot_analysis", kind: "CHAIN", status: "OK", duration_ms: 420.5 },
          { name: "agent.Reviewer", kind: "AGENT", status: "OK", duration_ms: 210.2 },
          { name: "tool.read_file_lines", kind: "TOOL", status: "OK", duration_ms: 35.1 },
        ],
      },
    },
  } as TaskView;

  render(<TaskInspector task={richTask} events={[]} taskId="t3" />);
  expect(screen.getByTestId("security-audit-banner")).toHaveTextContent("检测到间接提示词注入风险（2 处已隔离脱敏）");
  expect(screen.getByTestId("model-routing-card")).toHaveTextContent("7 次调用");
  expect(screen.getByTestId("model-routing-card")).toHaveTextContent("容灾降级 1");
  expect(screen.getByTestId("checkpoint-recovery-card")).toHaveTextContent("断点续跑生效");
  expect(screen.getByTestId("checkpoint-recovery-card")).toHaveTextContent("EvidenceMerged");
  expect(screen.getByTestId("span-waterfall")).toHaveTextContent("workflow.devpilot_analysis");
  expect(screen.getByTestId("span-waterfall")).toHaveTextContent("tool.read_file_lines");

  cleanup();
  render(<ChatThread turns={[{ id: "t3", prompt: "评审 PR", task: richTask }]} />);
  expect(screen.getByTestId("security-audit-banner")).toHaveTextContent("指令覆盖");
});
