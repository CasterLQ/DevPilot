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
