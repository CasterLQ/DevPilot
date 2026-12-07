"use client";

import { useEffect, useEffectEvent, useRef, useState, useSyncExternalStore } from "react";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useIdentity } from "@/hooks/use-identity";
import { useTaskStream, type WorkspaceTurn } from "@/hooks/use-task-stream";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { getSessionTurns } from "@/services/history";
import { SessionList } from "./session-list";
import { ChatThread } from "./chat-thread";
import { TaskComposer } from "./task-composer";
import { TaskInspector } from "./task-inspector";
import { projectPermissions } from "@/types/identity";
import { useResourceBoundary } from "@/hooks/use-resource-boundary";
import { cancelTask } from "@/services/tasks";
import { ApiError } from "@/types/api";

const subscribeToHydration = () => () => {};

export function WorkspaceView() {
  const hydrated = useSyncExternalStore(subscribeToHydration, () => true, () => false);
  const identity = useIdentity();
  const params = useSearchParams();
  const selectedProject = useWorkspaceStore((state) => state.projectId);
  const selectProject = useWorkspaceStore((state) => state.selectProject);
  const urlProject = params.get("project");
  const allowedUrlProject = identity.data?.projects.some((project) => project.project_id === urlProject);
  const projectId = allowedUrlProject ? urlProject! : selectedProject;
  useEffect(() => { if (allowedUrlProject && urlProject !== selectedProject) selectProject(urlProject!); }, [allowedUrlProject, selectProject, selectedProject, urlProject]);

  if (!hydrated || identity.isPending) return <div className="workspace-state">正在验证身份与项目…</div>;
  if (identity.isError) return <div className="workspace-alert" role="alert">{identity.error.message}</div>;
  if (!identity.data.projects.length) return <div className="workspace-state">当前账号没有可访问项目，请联系管理员分配角色。</div>;
  if (urlProject && !allowedUrlProject) return <div className="workspace-alert" role="alert">当前账号无权访问 URL 中的项目。<a href="/workspace" className="text-link">返回授权项目</a></div>;
  if (!projectId || selectedProject !== projectId) return <div className="workspace-state">正在切换项目…</div>;
  return <WorkspaceContent key={`${identity.data.tenant_id}:${identity.data.user_id}:${projectId}:${identity.data.projects.find((project) => project.project_id === projectId)?.role}`} userId={identity.data.user_id} projectId={projectId} canRun={projectPermissions(identity.data, projectId).analyze} canPropose={projectPermissions(identity.data, projectId).propose} />;
}

function WorkspaceContent({ userId, projectId, canRun, canPropose }: { userId: string; projectId: string; canRun: boolean; canPropose: boolean }) {
  const params = useSearchParams();
  const taskFromUrl = params.get("task") ?? "";
  const sessionFromUrl = params.get("session") ?? "";
  const stream = useTaskStream(userId, projectId);
  const cancellation = useResourceBoundary(userId, projectId, "analysis-cancel");
  const queryClient = useQueryClient();
  const requested = useRef("");
  const lastUrlTask = useRef("");
  const lastUrlSession = useRef("");
  const [panel, setPanel] = useState("chat");
  const [historyDenial, setHistoryDenial] = useState<{ id: string; message: string }>();
  const historyAccessError = historyDenial?.id === sessionFromUrl ? historyDenial.message : undefined;
  const busy = ["loading", "streaming", "reconnecting"].includes(stream.phase);
  const session = useInfiniteQuery({
    queryKey: scopedQueryKey(userId, projectId, "session", sessionFromUrl),
    queryFn: async ({ signal, pageParam }) => {
      try { return await getSessionTurns(sessionFromUrl, projectId, pageParam, signal); }
      catch (error) { if (error instanceof ApiError && [401, 403, 404].includes(error.status)) setHistoryDenial({ id: sessionFromUrl, message: error.message }); throw error; }
    },
    initialPageParam: 0,
    getNextPageParam: (page) => page.offset + page.items.length < page.total ? page.offset + page.limit : undefined,
    enabled: Boolean(sessionFromUrl) && !historyAccessError, retry: false,
  });
  const sessionMismatch = Boolean(sessionFromUrl && stream.task?.task_id === taskFromUrl && stream.task.session_id !== sessionFromUrl);
  const historyUnavailable = Boolean(historyAccessError || session.isError || sessionMismatch || stream.accessDenied || cancellation.accessError);
  const historyReady = !historyUnavailable && (!sessionFromUrl || session.isSuccess);
  const showStream = !historyUnavailable && (!sessionFromUrl || stream.sessionId === sessionFromUrl);
  const publishSession = stream.task?.workflow_id === "devpilot-publish-issue"
    || session.data?.pages.some((page) => page.items.some((item) => item.task.workflow_id === "devpilot-publish-issue"));
  const canSubmit = canRun && !stream.hasPendingSubmission && historyReady && !publishSession
    && (!taskFromUrl || busy || stream.task?.task_id === taskFromUrl);


  useEffect(() => {
    if (!stream.accessDenied && !historyAccessError) return;
    void queryClient.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "sessions") });
    if (stream.accessDenied) void queryClient.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "session", sessionFromUrl) });
  }, [historyAccessError, projectId, queryClient, sessionFromUrl, stream.accessDenied, userId]);

  // Bind the accepted task ID without interrupting its GET event stream.
  const restoreFromUrl = useEffectEvent((id: string) => { void stream.restore(id, true); });
  const clearFromUrl = useEffectEvent(() => { stream.newSession(); });
  const isResolvedSession = useEffectEvent(() => stream.task?.task_id === taskFromUrl && stream.task.session_id === sessionFromUrl);
  useEffect(() => {
    if (historyAccessError) {
      clearFromUrl();
      queryClient.removeQueries({ queryKey: scopedQueryKey(userId, projectId, "session", sessionFromUrl) });
    }
  }, [historyAccessError, projectId, queryClient, sessionFromUrl, userId]);
  useEffect(() => {
    const previousTask = lastUrlTask.current;
    const previousSession = lastUrlSession.current;
    lastUrlTask.current = taskFromUrl;
    lastUrlSession.current = sessionFromUrl;
    const sessionChanged = previousSession !== sessionFromUrl;
    if (!taskFromUrl) {
      if (previousTask || sessionChanged) { requested.current = ""; clearFromUrl(); }
      return;
    }
    // Adding the resolved session to this task URL preserves its current read.
    if (previousTask === taskFromUrl && !previousSession && isResolvedSession()) {
      requested.current = taskFromUrl;
      return;
    }
    if (requested.current !== taskFromUrl || sessionChanged && previousTask === taskFromUrl) {
      requested.current = taskFromUrl;
      restoreFromUrl(taskFromUrl);
      return () => { if (requested.current === taskFromUrl) requested.current = ""; };
    }
  }, [taskFromUrl, sessionFromUrl]);

  useEffect(() => {
    const latest = session.data?.pages[0]?.items[0]?.task;
    if (sessionFromUrl && !taskFromUrl && latest && !busy) {
      const query = new URLSearchParams({ project: projectId, session: sessionFromUrl, task: latest.task_id });
      window.history.replaceState(null, "", `/workspace?${query}`);
    }
  }, [sessionFromUrl, taskFromUrl, session.data, projectId, busy]);

  useEffect(() => {
    if (sessionFromUrl || !taskFromUrl || stream.task?.task_id !== taskFromUrl) return;
    const query = new URLSearchParams({ project: projectId, task: taskFromUrl, session: stream.task.session_id });
    window.history.replaceState(null, "", `/workspace?${query}`);
  }, [projectId, sessionFromUrl, stream.task, taskFromUrl]);

  function navigate(taskId?: string, sessionId?: string) {
    const query = new URLSearchParams({ project: projectId });
    if (taskId) query.set("task", taskId);
    if (sessionId) query.set("session", sessionId);
    window.history.pushState(null, "", `/workspace?${query}`);
  }

  function restoreTask(id: string, sessionId?: string) {
    if (requested.current === id) void stream.restore(id, true);
    navigate(id, sessionId);
    setPanel("chat");
  }

  function retryHistory() {
    setHistoryDenial(undefined);
    if (sessionFromUrl) void session.refetch();
    if (taskFromUrl) void stream.restore(taskFromUrl, true);
  }

  const turns = new Map<string, WorkspaceTurn>();
  for (const page of !historyUnavailable ? session.data?.pages ?? [] : []) for (const item of page.items) turns.set(item.task.task_id, { id: item.task.task_id, task: item.task, prompt: item.user_message ?? undefined });
  for (const turn of showStream ? stream.turns : []) turns.set(turn.id, { ...turns.get(turn.id), ...turn, task: turn.task ? { ...turns.get(turn.id)?.task, ...turn.task } : turns.get(turn.id)?.task, prompt: turn.prompt ?? turns.get(turn.id)?.prompt });

  return <div className="workspace-product">
    <div className="workspace-mobile-tabs" aria-label="工作台布局">{[["sessions", "会话"], ["chat", "对话"], ["inspector", "执行轨迹"]].map(([id, label]) => <button key={id} className="filter-button" type="button" aria-pressed={panel === id} onClick={() => setPanel(id)}>{label}</button>)}</div>
    <div className={`workspace-layout workspace-panel-${panel}`}>
      <SessionList userId={userId} projectId={projectId} activeSessionId={sessionFromUrl || stream.sessionId} busy={busy} onAccessDenied={(message) => setHistoryDenial({ id: sessionFromUrl, message })} onRetryAccess={retryHistory} onSelect={(id, taskId) => restoreTask(taskId, id)} onRestore={(id) => restoreTask(id)} onNew={() => { requested.current = ""; stream.newSession(); navigate(); setPanel("chat"); }} onDeleted={(id) => {
        if (id === sessionFromUrl || id === stream.sessionId) {
          requested.current = "";
          stream.newSession(id);
          setHistoryDenial(undefined);
          navigate();
          setPanel("chat");
        }
      }} />
      <section className="workspace-chat panel" aria-label="Agent 对话"><div className="chat-header"><div><p className="panel-overline">{projectId}</p><h1 className="panel-title">Agent 工作台</h1></div><span className="run-indicator" role="status">{stream.phase === "reconnecting" ? `正在重连（${stream.retryAttempt}）` : busy ? "读取执行事件中" : "连接就绪"}</span></div>
        <div className="workspace-state workspace-history-note">会话历史由服务器保存，可从左侧选择会话或刷新后继续。</div>
        {sessionFromUrl && session.isPending && !historyUnavailable && <p className="workspace-state">正在读取会话历史…</p>}
        {sessionMismatch && <div className="workspace-alert" role="alert">任务与会话不匹配，请从会话列表重新选择。</div>}
        {(historyAccessError || session.isError) && <div className="workspace-alert" role="alert">会话详情不可用：{historyAccessError ?? session.error?.message}<button className="text-link" type="button" onClick={retryHistory}>重新读取会话</button></div>}
        {!historyUnavailable && session.hasNextPage && <button className="text-link" type="button" disabled={session.isFetchingNextPage} onClick={() => void session.fetchNextPage()}>读取更多会话轮次</button>}
        <ChatThread turns={[...turns.values()].sort((a, b) => Number(a.task?.started_at ?? Infinity) - Number(b.task?.started_at ?? Infinity))} proposalScope={{ userId, projectId, canPropose }} onProposalAccessDenied={(message) => setHistoryDenial({ id: sessionFromUrl, message })} streamingText={busy && showStream ? stream.streamingText : undefined} streamingTaskId={showStream ? stream.taskId : undefined} />
        {stream.error && <div className="workspace-alert workspace-alert-error" role="alert">{stream.error}</div>}
        {cancellation.operationError && <div className="workspace-alert workspace-alert-error" role="alert">{cancellation.operationError}</div>}
        {stream.events.length > 0 && busy && <p className="live-stage">当前阶段：{stream.events.at(-1)?.stage ?? stream.events.at(-1)?.event_type}</p>}
        {stream.taskId && !busy && <div className="result-actions"><button type="button" className="text-link" onClick={() => void stream.restore(stream.taskId!, true)}>恢复事件流 / 刷新状态</button></div>}
        {stream.hasPendingSubmission && <div className="workspace-alert" role="alert">上次提交结果尚未确认。<button className="text-link" disabled={busy} onClick={() => void stream.retrySubmission((id) => { requested.current = id; navigate(id); })}>核对本次提交</button></div>}
        {stream.task && canRun && !stream.task.is_terminal && <button className="button button-stop" disabled={cancellation.busy || Boolean(cancellation.accessError)} onClick={async () => {
          stream.stop();
          const result = await cancellation.run((signal) => cancelTask(stream.taskId!, projectId, signal));
          if (result) await stream.restore(result.task.task_id, true);
        }}>取消后端任务</button>}
        <TaskComposer busy={busy} enabled={canSubmit} initialStarter={params.get("starter")} onStop={stream.stop} onSubmit={(text) => {
          void stream.submit(text, (id) => {
            requested.current = id;
            navigate(id, sessionFromUrl || undefined);
          }, sessionFromUrl || stream.sessionId).finally(() => {
            void queryClient.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "sessions") });
            void queryClient.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "session", sessionFromUrl) });
          });
        }} />
      </section>
      <TaskInspector task={showStream ? stream.task : undefined} events={showStream ? stream.events : []} taskId={showStream ? stream.taskId : undefined} />
    </div>
  </div>;
}
