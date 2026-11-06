"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type TaskEvent, type TaskView } from "@/types/api";
import { followTaskEvents, getTask, shouldFollowTask, streamTask } from "@/services/tasks";
import { mergeTaskEvents } from "@/services/events";
import { useWorkspaceStore } from "@/stores/workspace-store";

export type WorkspaceTurn = { id: string; prompt?: string; task?: TaskView; pending?: boolean };
type StreamState = {
  taskId?: string; task?: TaskView; sessionId?: string; events: TaskEvent[]; turns: WorkspaceTurn[];
  phase: "idle" | "loading" | "streaming" | "reconnecting" | "interrupted" | "error";
  error: string; retryAttempt: number; accessDenied: boolean;
};
const empty: StreamState = { events: [], turns: [], phase: "idle", error: "", retryAttempt: 0, accessDenied: false };

export function useTaskStream(userId: string, projectId: string) {
  const [state, setState] = useState<StreamState>(empty);
  const active = useRef<{ controller: AbortController; unregister: () => void } | null>(null);
  const generation = useRef(0);

  const begin = useCallback(() => {
    generation.current++;
    active.current?.controller.abort();
    active.current?.unregister();
    const controller = new AbortController();
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    active.current = { controller, unregister };
    const requestGeneration = generation.current;
    const current = () => {
      const scope = useWorkspaceStore.getState();
      return requestGeneration === generation.current && !controller.signal.aborted && scope.userId === userId && scope.projectId === projectId;
    };
    const finish = () => { unregister(); if (active.current?.controller === controller) active.current = null; };
    return { controller, current, finish };
  }, [projectId, userId]);

  useEffect(() => () => {
    generation.current++;
    active.current?.controller.abort();
    active.current?.unregister();
    active.current = null;
  }, [projectId, userId]);

  const newSession = useCallback(() => {
    generation.current++;
    active.current?.controller.abort();
    active.current?.unregister();
    active.current = null;
    setState(empty);
  }, []);

  const failure = (error: unknown) => {
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      setState({ ...empty, phase: "error", error: error.message, accessDenied: true });
    } else setState((prior) => ({ ...prior, phase: "error", error: error instanceof ApiError ? error.message : "连接中断或响应无效；请按任务 ID 恢复，避免重复提交。" }));
  };

  const accept = (task: TaskView, replace: boolean, savedTurns?: WorkspaceTurn[]) => {
    if (task.project_id !== projectId) throw new ApiError(409, "任务不属于当前项目");
    setState((prior) => ({ ...prior, taskId: task.task_id, sessionId: task.session_id, task,
      events: mergeTaskEvents(prior.events, task.events),
      phase: task.status === "ERROR" ? "error" : shouldFollowTask(task) ? "interrupted" : "idle",
      error: task.status === "ERROR" ? "任务执行失败，请查看执行轨迹与原因。" : "",
      turns: replace ? [{ id: task.task_id, task }] : [...(savedTurns ?? prior.turns).filter((turn) => turn.id !== task.task_id && !turn.pending), { ...(savedTurns ?? prior.turns).find((turn) => turn.id === task.task_id || turn.pending), id: task.task_id, task, pending: false }],
    }));
  };

  async function submit(prompt: string, onTaskId?: (id: string) => void, sessionId = state.sessionId) {
    if (active.current) return;
    const { controller, current, finish } = begin();
    setState((prior) => ({ ...prior, sessionId, task: undefined, taskId: undefined, events: [], error: "", accessDenied: false, phase: "streaming", retryAttempt: 0, turns: [...(prior.sessionId === sessionId ? prior.turns : []), { id: crypto.randomUUID(), prompt, pending: true }] }));
    try {
      const run = await streamTask({ project_id: projectId, message: prompt, stream: true, session_id: sessionId }, controller.signal,
        (event) => { if (current()) setState((prior) => ({ ...prior, events: mergeTaskEvents(prior.events, [event]) })); },
        (id) => { if (current()) { setState((prior) => ({ ...prior, taskId: id })); onTaskId?.(id); } },
        (attempt) => { if (current()) setState((prior) => ({ ...prior, phase: "reconnecting", retryAttempt: attempt })); },
      );
      if (!current()) return;
      if (run.result) accept(run.result, false);
      else setState((prior) => ({ ...prior, phase: "interrupted", error: "未收到任务 ID，请勿自动重复提交。" }));
    } catch (error) { if (current()) failure(error); } finally { finish(); }
  }

  async function restore(taskId: string, follow = false) {
    const previous = state;
    const { controller, current, finish } = begin();
    setState({ ...empty, taskId, phase: "loading" });
    try {
      let task = await getTask(taskId, projectId, controller.signal);
      if (!current()) return;
      const sameSession = previous.sessionId === task.session_id;
      accept(task, !sameSession, sameSession ? previous.turns : undefined);
      if (follow && shouldFollowTask(task)) {
        setState((prior) => ({ ...prior, phase: "streaming" }));
        task = await followTaskEvents(taskId, projectId, { signal: controller.signal, cursor: task.cursor, seen: new Set(task.events.map((event) => event.event_id)),
          onEvent: (event) => { if (current()) setState((prior) => ({ ...prior, events: mergeTaskEvents(prior.events, [event]) })); },
          onReconnect: (attempt) => { if (current()) setState((prior) => ({ ...prior, phase: "reconnecting", retryAttempt: attempt })); },
        });
        if (current()) accept(task, false);
      }
    } catch (error) { if (current()) failure(error); } finally { finish(); }
  }

  function stop() {
    generation.current++;
    active.current?.controller.abort();
    active.current?.unregister();
    active.current = null;
    setState((prior) => ({ ...prior, turns: prior.turns.map((turn) => ({ ...turn, pending: false })), phase: "interrupted", error: "已断开浏览器事件连接，后端任务仍可继续。可手动恢复事件流。" }));
  }

  return { ...state, submit, restore, stop, newSession };
}
