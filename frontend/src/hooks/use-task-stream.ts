"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, type TaskEvent, type TaskView } from "@/types/api";
import { followTaskEvents, getTask, shouldFollowTask, streamTask } from "@/services/tasks";
import { assembleStreamedOutput, mergeTaskEvents } from "@/services/events";
import { readTaskIntent, saveTaskIntent, taskIntentKey, type TaskIntent } from "@/services/task-intent";
import { useWorkspaceStore } from "@/stores/workspace-store";

export type WorkspaceTurn = { id: string; prompt?: string; task?: TaskView; pending?: boolean };
type StreamState = {
  taskId?: string; task?: TaskView; sessionId?: string; events: TaskEvent[]; turns: WorkspaceTurn[];
  phase: "idle" | "loading" | "streaming" | "reconnecting" | "interrupted" | "error";
  error: string; retryAttempt: number; accessDenied: boolean; hasPendingSubmission?: boolean;
};
const empty: StreamState = { events: [], turns: [], phase: "idle", error: "", retryAttempt: 0, accessDenied: false };

export function useTaskStream(userId: string, projectId: string) {
  const tenantId = useWorkspaceStore.getState().tenantId ?? "";
  const storageKey = taskIntentKey(tenantId, userId, projectId);
  const [initialIntent] = useState(() => readTaskIntent(storageKey));
  const intent = useRef<TaskIntent | null>(initialIntent);
  const [state, setState] = useState<StreamState>(() => ({ ...empty, hasPendingSubmission: Boolean(initialIntent) }));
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
      return requestGeneration === generation.current && !controller.signal.aborted && scope.userId === userId && scope.projectId === projectId && scope.tenantId === tenantId;
    };
    const finish = () => { unregister(); if (active.current?.controller === controller) active.current = null; };
    return { controller, current, finish };
  }, [projectId, userId, tenantId]);

  useEffect(() => () => {
    generation.current++;
    active.current?.controller.abort();
    active.current?.unregister();
    active.current = null;
  }, [projectId, userId, tenantId]);

  const newSession = useCallback((deletedSessionId?: string) => {
    if (deletedSessionId && intent.current?.session_id === deletedSessionId) {
      intent.current = null;
      saveTaskIntent(storageKey, null);
    }
    generation.current++;
    active.current?.controller.abort();
    active.current?.unregister();
    active.current = null;
    setState({ ...empty, hasPendingSubmission: Boolean(intent.current) });
  }, [storageKey]);

  const failure = (error: unknown) => {
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      setState({ ...empty, phase: "error", error: error.message, accessDenied: true });
    } else setState((prior) => ({ ...prior, phase: "error", error: error instanceof ApiError ? error.message : "连接中断或响应无效；请按任务 ID 恢复，避免重复提交。" }));
  };

  const accept = (task: TaskView, replace: boolean, savedTurns?: WorkspaceTurn[]) => {
    if (task.project_id !== projectId) throw new ApiError(409, "任务不属于当前项目");
    setState((prior) => ({ ...prior, taskId: task.task_id, sessionId: task.session_id, task,
      events: mergeTaskEvents(prior.events, task.events),
      phase: task.status === "FAILED" ? "error" : shouldFollowTask(task) ? "interrupted" : "idle",
      error: task.status === "FAILED" ? "任务执行失败，请查看执行轨迹与原因。" : "",
      turns: replace ? [{ id: task.task_id, task }] : [...(savedTurns ?? prior.turns).filter((turn) => turn.id !== task.task_id && !turn.pending), { ...(savedTurns ?? prior.turns).find((turn) => turn.id === task.task_id || turn.pending), id: task.task_id, task, pending: false }],
    }));
  };

  async function submit(prompt: string, onTaskId?: (id: string) => void, sessionId = state.sessionId, retry = false) {
    if (active.current || intent.current && !retry) return;
    if (!retry) intent.current = { key: crypto.randomUUID(), project_id: projectId, message: prompt, ...(sessionId ? { session_id: sessionId } : {}) };
    if (!intent.current) return;
    const submission = intent.current;
    saveTaskIntent(storageKey, submission);
    const { controller, current, finish } = begin();
    setState((prior) => ({ ...prior, sessionId, task: undefined, taskId: undefined, events: [], error: "", accessDenied: false, phase: "streaming", retryAttempt: 0, turns: [...(prior.sessionId === sessionId ? prior.turns : []), { id: crypto.randomUUID(), prompt, pending: true }] }));
    try {
      const run = await streamTask({ ...submission, idempotencyKey: submission.key }, controller.signal,
        (event) => { if (current()) setState((prior) => ({ ...prior, events: mergeTaskEvents(prior.events, [event]) })); },
        (id, task) => {
          if (current()) {
            intent.current = null;
            saveTaskIntent(storageKey, null);
            setState((prior) => ({ ...prior, taskId: id, task, sessionId: task?.session_id, hasPendingSubmission: false,
              turns: prior.turns.map((turn) => turn.pending ? { ...turn, id, task, pending: false } : turn),
            }));
            onTaskId?.(id);
          }
        },
        (attempt) => { if (current()) setState((prior) => ({ ...prior, phase: "reconnecting", retryAttempt: attempt })); },
      );
      if (!current()) return;
      if (run.result) accept(run.result, false);
      else setState((prior) => ({ ...prior, phase: "interrupted", error: "未收到任务 ID，请勿自动重复提交。" }));
    } catch (error) {
      if (current()) {
        if (error instanceof ApiError && error.status < 500 && error.status !== 429) {
          intent.current = null;
          saveTaskIntent(storageKey, null);
        }
        failure(error);
        setState((prior) => ({ ...prior, hasPendingSubmission: Boolean(intent.current) }));
      }
    } finally { finish(); }
  }

  async function retrySubmission(onTaskId?: (id: string) => void) {
    if (intent.current) return submit(intent.current.message, onTaskId, intent.current.session_id, true);
  }

  async function restore(taskId: string, follow = false) {
    const previous = state;
    const { controller, current, finish } = begin();
    const sameTask = previous.taskId === taskId;
    setState({ ...empty, taskId, events: sameTask ? previous.events : [], phase: "loading", hasPendingSubmission: Boolean(intent.current) });
    try {
      let task = await getTask(taskId, projectId, controller.signal);
      if (!current()) return;
      const sameSession = previous.sessionId === task.session_id;
      accept(task, !sameSession, sameSession ? previous.turns : undefined);
      if (follow) {
        setState((prior) => ({ ...prior, phase: "streaming" }));
        task = await followTaskEvents(taskId, projectId, { signal: controller.signal, cursor: sameTask ? previous.events.at(-1)?.event_id : undefined, seen: new Set((sameTask ? previous.events : []).map((event) => event.event_id)),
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
    setState((prior) => ({ ...prior, hasPendingSubmission: Boolean(intent.current), turns: prior.turns.map((turn) => ({ ...turn, pending: false })), phase: "interrupted", error: "已断开浏览器事件连接，后端任务仍可继续。可手动恢复事件流。" }));
  }

  const streamingText = assembleStreamedOutput(state.events);
  return { ...state, streamingText, submit, retrySubmission, restore, stop, newSession };
}
