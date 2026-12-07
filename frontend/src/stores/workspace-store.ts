import { create } from "zustand";
import { clearProposalIntents } from "@/services/action-intent";
import { clearTaskIntents } from "@/services/task-intent";

type WorkspaceState = {
  tenantId: string | null;
  userId: string | null;
  projectId: string | null;
  streams: Set<AbortController>;
  setIdentity: (userId: string, authorizedProjects: string[], preferredProject?: string | null, tenantId?: string) => void;
  selectProject: (projectId: string) => void;
  registerStream: (controller: AbortController) => () => void;
  abortStreams: () => void;
  reset: () => void;
};

export const useWorkspaceStore = create<WorkspaceState>((set, get) => ({
  tenantId: null,
  userId: null,
  projectId: null,
  streams: new Set(),
  setIdentity: (userId, authorizedProjects, preferredProject, tenantId) => {
    const current = get();
    const changedIdentity = current.userId !== userId || current.tenantId !== (tenantId ?? null);
    if (current.userId && changedIdentity) { clearProposalIntents(current.userId); clearTaskIntents(); }
    const projectId = preferredProject && authorizedProjects.includes(preferredProject)
      ? preferredProject
      : authorizedProjects.includes(current.projectId ?? "") ? current.projectId : authorizedProjects[0] ?? null;
    if (changedIdentity || (current.projectId && current.projectId !== projectId)) {
      get().abortStreams();
    }
    set({ userId, projectId, tenantId: tenantId ?? null });
  },
  selectProject: (projectId) => {
    if (get().projectId === projectId) return;
    get().abortStreams();
    set({ projectId });
  },
  registerStream: (controller) => {
    set((state) => ({ streams: new Set(state.streams).add(controller) }));
    return () => set((state) => {
      const streams = new Set(state.streams);
      streams.delete(controller);
      return { streams };
    });
  },
  abortStreams: () => {
    for (const controller of get().streams) controller.abort();
    set({ streams: new Set() });
  },
  reset: () => {
    clearProposalIntents();
    clearTaskIntents();
    get().abortStreams();
    set({ userId: null, projectId: null, tenantId: null });
  },
}));

export function scopedQueryKey(userId: string, projectId: string, ...parts: (string | number)[]) {
  return ["user", userId, "tenant", useWorkspaceStore.getState().tenantId ?? "", "project", projectId, ...parts] as const;
}
