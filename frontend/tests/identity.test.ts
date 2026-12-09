import { expect, it } from "vitest";
import { CurrentIdentitySchema } from "@/types/schemas";
import { projectPermissions } from "@/types/identity";
import { moduleAccess } from "@/services/module-access";
import { scopedQueryKey, useWorkspaceStore } from "@/stores/workspace-store";
const source = {
  tenant_id: "tenant-a",
  user_id: "alice",
  projects: [{ project_id: "p1", role: "READER" }],
  capabilities: {
    analysis: true,
    knowledge: true,
    memory: true,
    mcp_readonly: true,
    governance_backend: true,
    governance: false,
    github_writer: false,
  },
};
it("uses tenant-scoped native roles and combines deployment and project permissions", () => {
  const identity = CurrentIdentitySchema.parse(source);
  expect(identity.projects[0].roles).toEqual(["READER"]);
  expect(projectPermissions(identity, "p1")).toMatchObject({
    read: true,
    analyze: false,
    checkMcp: false,
    editMemory: false,
    approve: false,
  });
  const admin = CurrentIdentitySchema.parse({
    ...source,
    projects: [{ project_id: "p1", role: "ADMIN" }],
  });
  expect(projectPermissions(admin, "p1")).toMatchObject({
    analyze: true,
    checkMcp: true,
    diagnostics: true,
    governance: false,
  });
  expect(moduleAccess("/approvals", admin, "p1").ready).toBe(true);
  expect(moduleAccess("/approvals", identity, "p1").ready).toBe(false);
  expect(projectPermissions(admin, "missing").read).toBe(false);
});
it("rejects old identity DTOs and opens only migrated modules", () => {
  expect(
    CurrentIdentitySchema.safeParse({
      user_id: "alice",
      projects: [{ project_id: "p1", roles: ["developer"] }],
    }).success,
  ).toBe(false);
  const identity = CurrentIdentitySchema.parse(source);
  expect(moduleAccess("/settings", identity, "p1").ready).toBe(true);
  expect(moduleAccess("/workspace", identity, "p1").ready).toBe(true);
  expect(moduleAccess("/knowledge", identity, "p1").ready).toBe(true);
  expect(moduleAccess("/approvals", identity, "p1").ready).toBe(false);
  const analyst = CurrentIdentitySchema.parse({
    ...source,
    projects: [{ project_id: "p1", role: "ANALYST" }],
  });
  expect(projectPermissions(analyst, "p1").role).toBe("ANALYST");
  expect(moduleAccess("/quota", identity, "p1").ready).toBe(true);
  expect(moduleAccess("/diagnostics", identity, "p1").ready).toBe(false);
  const admin = CurrentIdentitySchema.parse({
    ...source,
    projects: [{ project_id: "p1", role: "ADMIN" }],
  });
  expect(moduleAccess("/diagnostics", admin, "p1").ready).toBe(true);
});

it("isolates the same user in different tenants and aborts the previous stream", () => {
  const store = useWorkspaceStore.getState();
  store.setIdentity("alice", ["p1"], "p1", "tenant-a");
  const previous = scopedQueryKey("alice", "p1", "tasks");
  const controller = new AbortController();
  store.registerStream(controller);
  store.setIdentity("alice", ["p1"], "p1", "tenant-b");
  expect(controller.signal.aborted).toBe(true);
  expect(scopedQueryKey("alice", "p1", "tasks")).not.toEqual(previous);
  store.reset();
});
