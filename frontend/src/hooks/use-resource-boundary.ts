"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { ApiError } from "@/types/api";

export function resourceError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 400) return "输入未被接受，请检查内容、编码或敏感信息";
    if (error.status === 409) return error.message;
    if (error.status === 413) return "文件超出允许大小";
    if (error.status === 422) return "参数或内容长度无效，请修改后提交";
    if ([502, 503, 504].includes(error.status)) return "操作结果需要核对，请刷新实际状态后决定后续操作";
    return error.message;
  }
  return error instanceof Error ? error.message : "请求失败，请重新读取实际状态";
}

export function useResourceBoundary(userId: string, projectId: string, resource: string) {
  const client = useQueryClient();
  const active = useRef(false);
  const pending = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [accessError, setAccessError] = useState<string | null>(null);
  const [operationError, setOperationError] = useState<string | null>(null);
  const cancel = useCallback(() => {
    pending.current?.abort();
    pending.current = null;
    if (active.current) { setBusy(false); setOperationError(null); }
  }, []);
  const onError = useCallback((error: unknown) => {
    if (active.current && error instanceof ApiError && [401, 403, 404].includes(error.status)) {
      setAccessError(error.message);
      setBusy(false);
    }
  }, [setAccessError, setBusy]);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      pending.current?.abort();
      const key = scopedQueryKey(userId, projectId, resource);
      void client.cancelQueries({ queryKey: key });
      client.removeQueries({ queryKey: key });
    };
  }, [client, projectId, resource, userId]);
  useEffect(() => {
    if (!accessError) return;
    pending.current?.abort();
    const key = scopedQueryKey(userId, projectId);
    void client.cancelQueries({ queryKey: key });
    client.removeQueries({ queryKey: key });
  }, [accessError, client, projectId, userId]);

  async function run<T>(operation: (signal: AbortSignal) => Promise<T>): Promise<T | undefined> {
    if (pending.current || accessError) return;
    const controller = new AbortController();
    pending.current = controller;
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    setBusy(true); setOperationError(null);
    let result: T | undefined;
    try {
      result = await operation(controller.signal);
      controller.signal.throwIfAborted();
    } catch (error) {
      if (active.current && !controller.signal.aborted) { onError(error); setOperationError(resourceError(error)); }
    } finally {
      unregister();
      if (active.current && !controller.signal.aborted) {
        await client.invalidateQueries({ queryKey: scopedQueryKey(userId, projectId, resource) });
        if (resource === "memories") await client.invalidateQueries({ queryKey: ["user", userId], predicate: (query) => ["memories", "session", "sessions"].some((part) => query.queryKey.includes(part)) });
        if (active.current) setBusy(false);
      }
      if (pending.current === controller) pending.current = null;
    }
    return active.current && !controller.signal.aborted ? result : undefined;
  }
  async function retryAccess(verify: (signal: AbortSignal) => Promise<unknown>) {
    if (pending.current && !pending.current.signal.aborted) return;
    const controller = new AbortController();
    pending.current = controller;
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    setBusy(true);
    try {
      await verify(controller.signal);
      controller.signal.throwIfAborted();
      if (active.current) { setAccessError(null); setOperationError(null); }
    } catch (error) {
      if (active.current && !controller.signal.aborted) setAccessError(resourceError(error));
    } finally {
      unregister();
      if (active.current && !controller.signal.aborted) setBusy(false);
      if (pending.current === controller) pending.current = null;
    }
  }
  return { accessError, operationError, busy, onError, run, retryAccess, cancel };
}
