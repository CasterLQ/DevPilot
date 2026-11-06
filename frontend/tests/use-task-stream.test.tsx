import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useTaskStream } from "@/hooks/use-task-stream";
import { useWorkspaceStore } from "@/stores/workspace-store";

afterEach(() => { useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });
const task = (id: string) => ({ task_id: id, run_id: id, session_id: "s1", project_id: "p1", status: "COMPLETED", lifecycle: "completed", outcome: "completed", task_completed: true, content: { message: id }, events: [] });
function scope() { useWorkspaceStore.getState().setIdentity("alice", ["p1"], "p1"); }

it("ignores a late task read after another task has been selected", async () => {
  scope();
  let resolveOld!: (response: Response) => void;
  vi.stubGlobal("fetch", vi.fn().mockImplementationOnce(() => new Promise<Response>((resolve) => { resolveOld = resolve; })).mockResolvedValueOnce(new Response(JSON.stringify(task("new")))));
  const { result } = renderHook(() => useTaskStream("alice", "p1"));
  let old!: Promise<void>;
  act(() => { old = result.current.restore("old"); });
  await act(async () => { await result.current.restore("new"); });
  await act(async () => { resolveOld(new Response(JSON.stringify(task("old")))); await old; });
  expect(result.current.task?.task_id).toBe("new");
});

it("stops and clears private task state on permission loss", async () => {
  scope();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(task("first")))).mockResolvedValueOnce(new Response("{}", { status: 403 })));
  const { result } = renderHook(() => useTaskStream("alice", "p1"));
  await act(async () => { await result.current.restore("first"); });
  expect(result.current.task?.task_id).toBe("first");
  await act(async () => { await result.current.restore("second"); });
  expect(result.current.task).toBeUndefined();
  expect(result.current.events).toEqual([]);
  expect(result.current.error).toContain("权限");
});

it("aborts an active read when leaving the workspace", async () => {
  scope();
  let signal: AbortSignal | undefined;
  vi.stubGlobal("fetch", vi.fn().mockImplementation((_url, init) => { signal = init.signal; return new Promise(() => {}); }));
  const { result, unmount } = renderHook(() => useTaskStream("alice", "p1"));
  act(() => { void result.current.restore("task-1"); });
  await waitFor(() => expect(signal).toBeDefined());
  unmount();
  expect(signal?.aborted).toBe(true);
});

it("does not mix turns when following a task in another session", async () => {
  scope();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response(JSON.stringify(task("session-a-task")))).mockResolvedValueOnce(new Response(JSON.stringify({ ...task("session-b-task"), session_id: "s2" }))));
  const { result } = renderHook(() => useTaskStream("alice", "p1"));
  await act(async () => { await result.current.restore("session-a-task", true); });
  await act(async () => { await result.current.restore("session-b-task", true); });
  expect(result.current.turns.map((turn) => turn.id)).toEqual(["session-b-task"]);
  expect(result.current.sessionId).toBe("s2");
});
