"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { findSourceProposal, getAction, parseActionPreview, proposeAction } from "@/services/approvals";
import { clearProposalIntents, getOrCreateProposalIntent, getProposalIntent, markProposalSubmitted, rememberProposalAction, type ProposalScope } from "@/services/action-intent";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { ApiError, type ActionPreview } from "@/types/api";

type ProposalState = {
  phase: "checking" | "ready" | "submitting" | "uncertain" | "resolved" | "blocked";
  preview: ActionPreview | null;
  error: string;
  storageLimited: boolean;
};
const checking: ProposalState = { phase: "checking", preview: null, error: "", storageLimited: false };

function messageForError(error: unknown) {
  return error instanceof ApiError ? error.message : "提案读取或创建未完成，请核对已有记录";
}

export function useProposal(scope: ProposalScope, open: boolean, onAccessDenied?: (message: string) => void) {
  const { userId, projectId, sourceTaskId } = scope;
  const client = useQueryClient();
  const [state, setState] = useState<ProposalState>(checking);
  const [revision, setRevision] = useState(0);
  const generation = useRef(0);
  const request = useRef<AbortController | null>(null);

  function isCurrent(controller: AbortController, version: number) {
    const active = useWorkspaceStore.getState();
    return version === generation.current && !controller.signal.aborted && active.userId === userId && active.projectId === projectId;
  }

  const handleAccessRefusal = useCallback((error: unknown) => {
    if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      clearProposalIntents(userId);
      onAccessDenied?.(error.message);
      void client.invalidateQueries({ queryKey: ["identity"] });
      client.removeQueries({ queryKey: scopedQueryKey(userId, projectId, "approvals") });
      client.removeQueries({ queryKey: scopedQueryKey(userId, projectId, "approval") });
    }
  }, [client, onAccessDenied, projectId, userId]);

  function failClosed(error: unknown) {
    handleAccessRefusal(error);
    setState({ ...checking, phase: "blocked", error: messageForError(error) });
  }

  useEffect(() => {
    if (!open) return;
    const version = ++generation.current;
    const controller = new AbortController();
    request.current = controller;
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    const current = () => {
      const active = useWorkspaceStore.getState();
      return version === generation.current && !controller.signal.aborted && active.userId === userId && active.projectId === projectId;
    };
    async function load() {
      setState(checking);
      try {
        const expected = { userId, projectId, sourceTaskId };
        const intent = getProposalIntent(expected);
        const preview = intent?.actionId
          ? parseActionPreview(await getAction(intent.actionId, projectId, controller.signal), { project_id: projectId, user_id: userId, source_task_id: sourceTaskId })
          : await findSourceProposal(sourceTaskId, { userId, projectId }, controller.signal);
        if (!current()) return;
        if (preview) {
          if (intent) rememberProposalAction(expected, preview.action_id);
          setState({ phase: "resolved", preview, error: "", storageLimited: intent?.persisted === false });
        } else {
          setState({ phase: intent?.submitted ? "uncertain" : "ready", preview: null, error: "", storageLimited: intent?.persisted === false });
        }
      } catch (error) {
        if (current()) {
          handleAccessRefusal(error);
          setState({ ...checking, phase: "blocked", error: messageForError(error) });
        }
      } finally {
        unregister();
        if (request.current === controller) request.current = null;
      }
    }
    void load();
    return () => {
      generation.current = version + 1;
      controller.abort();
      request.current?.abort();
      request.current = null;
      unregister();
    };
  }, [handleAccessRefusal, open, projectId, revision, sourceTaskId, userId]);

  async function submit() {
    if (!open || request.current || !["ready", "uncertain"].includes(state.phase)) return;
    const controller = new AbortController();
    const version = generation.current;
    if (!isCurrent(controller, version)) return;
    request.current = controller;
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    try {
      const intentKey = getOrCreateProposalIntent(scope);
      const intent = markProposalSubmitted(scope);
      setState({ phase: "submitting", preview: null, error: "", storageLimited: !intent.persisted });
      const preview = await proposeAction(sourceTaskId, intentKey, { userId, projectId }, controller.signal);
      if (!isCurrent(controller, version)) return;
      const saved = rememberProposalAction(scope, preview.action_id);
      setState({ phase: "resolved", preview, error: "", storageLimited: !saved.persisted });
      void client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, "approvals") });
    } catch (error) {
      if (!isCurrent(controller, version)) return;
      if (error instanceof ApiError && [401, 403, 404, 409].includes(error.status)) failClosed(error);
      else {
        const intent = getProposalIntent(scope);
        setState({ phase: "uncertain", preview: null, error: messageForError(error), storageLimited: intent?.persisted === false });
      }
    } finally {
      unregister();
      if (request.current === controller) request.current = null;
    }
  }

  return { ...state, submit, refresh: () => setRevision((prior) => prior + 1) };
}
