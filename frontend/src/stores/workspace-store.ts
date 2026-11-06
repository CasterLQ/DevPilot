import { create } from "zustand";
import { clearProposalIntents } from "@/services/action-intent";

type WorkspaceState = {
  userId: string | null;
  projectId: string | null;
  streams: Set<AbortController>;
  setIdentity: (userId: string, authorizedProjects: string[], preferredProject?: string | null) => void;
  selectProject: (projectId: string) => void;
  registerStream: (controller: AbortController) => () => void;
  abortStreams: () => void;
  reset: () => void;
};

export const useWorkspaceStore = create<WorkspaceState>((set, get) => ({
  userId: null,
  projectId: null,
  streams: new Set(),
  setIdentity: (userId, authorizedProjects, preferredProject) => {
    const current = get();
    if (current.userId && current.userId !== userId) clearProposalIntents(current.userId);
    const projectId = preferredProject && authorizedProjects.includes(preferredProject)
      ? preferredProject
      : authorizedProjects.includes(current.projectId ?? "") ? current.projectId : authorizedProjects[0] ?? null;
    if ((current.userId && current.userId !== userId) || (current.projectId && current.projectId !== projectId)) {
      get().abortStreams();
    }
    set({ userId, projectId });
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
    get().abortStreams();
    set({ userId: null, projectId: null });
  },
}));

export function scopedQueryKey(userId: string, projectId: string, ...parts: (string | number)[]) {
  return ["user", userId, "project", projectId, ...parts] as const;
}
