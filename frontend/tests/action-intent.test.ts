import { afterEach, describe, expect, it, vi } from "vitest";
import { clearProposalIntents, getOrCreateProposalIntent, getProposalIntent, markProposalSubmitted, rememberProposalAction } from "@/services/action-intent";

const scope = { userId: "alice", projectId: "project-1", sourceTaskId: "source-1" };
afterEach(() => { vi.restoreAllMocks(); clearProposalIntents(); sessionStorage.clear(); vi.resetModules(); });

describe("same-tab proposal intent recovery", () => {
  it("reuses one intent and stores only recovery identifiers across module reload", async () => {
    const key = getOrCreateProposalIntent(scope);
    expect(getOrCreateProposalIntent(scope)).toBe(key);
    markProposalSubmitted(scope);
    rememberProposalAction(scope, "action-1");
    vi.resetModules();
    const reloaded = await import("@/services/action-intent");
    expect(reloaded.getProposalIntent(scope)).toMatchObject({ intentKey: key, submitted: true, actionId: "action-1", persisted: true });
    const saved = JSON.parse(sessionStorage.getItem(sessionStorage.key(0)!)!);
    expect(Object.keys(saved).sort()).toEqual(["actionId", "intentKey", "projectId", "sourceTaskId", "submitted", "userId", "version"]);
  });

  it("isolates users, projects and source tasks", () => {
    const keys = [getOrCreateProposalIntent(scope), getOrCreateProposalIntent({ ...scope, userId: "bob" }), getOrCreateProposalIntent({ ...scope, projectId: "other" }), getOrCreateProposalIntent({ ...scope, sourceTaskId: "source-2" })];
    expect(new Set(keys).size).toBe(4);
  });

  it("keeps the same in-memory key and marks degraded recovery when storage fails", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("Denied", "SecurityError"); });
    const key = getOrCreateProposalIntent(scope);
    markProposalSubmitted(scope);
    expect(getProposalIntent(scope)).toMatchObject({ intentKey: key, submitted: true, persisted: false });
    expect(getOrCreateProposalIntent(scope)).toBe(key);
  });

  it("preserves the sent marker if a previously working store stops accepting writes", () => {
    const key = getOrCreateProposalIntent(scope);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    markProposalSubmitted(scope);
    expect(getProposalIntent(scope)).toMatchObject({ intentKey: key, submitted: true, persisted: false });
  });

  it("rejects damaged stored intent metadata instead of silently allocating a new key", async () => {
    getOrCreateProposalIntent(scope);
    sessionStorage.setItem(sessionStorage.key(0)!, JSON.stringify({ intentKey: "lost" }));
    vi.resetModules();
    const reloaded = await import("@/services/action-intent");
    expect(() => reloaded.getOrCreateProposalIntent(scope)).toThrow();
  });

  it("clears an invalidated user's intents while retaining unrelated browser storage", () => {
    sessionStorage.setItem("unrelated-setting", "keep");
    getOrCreateProposalIntent(scope);
    const bob = { ...scope, userId: "bob" };
    const bobKey = getOrCreateProposalIntent(bob);
    clearProposalIntents("alice");
    expect(getProposalIntent(scope)).toBeNull();
    expect(getProposalIntent(bob)?.intentKey).toBe(bobKey);
    expect(sessionStorage.getItem("unrelated-setting")).toBe("keep");
  });
});
