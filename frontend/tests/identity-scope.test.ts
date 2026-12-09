import { describe, expect, it } from "vitest";

import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
import { getOrCreateProposalIntent, getProposalIntent } from "@/services/action-intent";

describe("identity and project scope", () => {
  it("clears proposal intent metadata on user replacement and logout", () => {
    const alice = { userId: "alice", projectId: "project-1", sourceTaskId: "source-1" };
    const bob = { ...alice, userId: "bob" };
    useWorkspaceStore.getState().setIdentity("alice", ["project-1"], "project-1");
    getOrCreateProposalIntent(alice);
    getOrCreateProposalIntent(bob);
    useWorkspaceStore.getState().setIdentity("bob", ["project-1"], "project-1");
    expect(getProposalIntent(alice)).toBeNull();
    expect(getProposalIntent(bob)).not.toBeNull();
    useWorkspaceStore.getState().reset();
    expect(getProposalIntent(bob)).toBeNull();
  });
  it("includes authenticated user, tenant and project in resource keys", () => {
    useWorkspaceStore.getState().setIdentity("user-1", ["project-1"], "project-1", "tenant-1");
    expect(scopedQueryKey("user-1", "project-1", "tasks", "task-1")).toEqual([
      "user", "user-1", "tenant", "tenant-1", "project", "project-1", "tasks", "task-1",
    ]);
    useWorkspaceStore.getState().reset();
    expect(scopedQueryKey("user-1", "project-1", "tasks", "task-1")).toEqual([
      "user", "user-1", "tenant", "", "project", "project-1", "tasks", "task-1",
    ]);
  });

  it("aborts registered streams and clears the active project when identity changes", () => {
    const controller = new AbortController();
    const unregister = useWorkspaceStore.getState().registerStream(controller);
    useWorkspaceStore.getState().setIdentity("user-1", ["project-1"], "project-1");
    useWorkspaceStore.getState().setIdentity("user-2", ["project-2"], "project-2");
    expect(controller.signal.aborted).toBe(true);
    expect(useWorkspaceStore.getState().userId).toBe("user-2");
    expect(useWorkspaceStore.getState().projectId).toBe("project-2");
    unregister();
    useWorkspaceStore.getState().reset();
  });
});
