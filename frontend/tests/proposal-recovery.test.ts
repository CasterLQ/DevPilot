import { afterEach, expect, it, vi } from "vitest";
import { findSourceProposal } from "@/services/approvals";
import { actionPreview } from "./fixtures/governance";
afterEach(() => vi.unstubAllGlobals());

it("finds the owner's matching source proposal beyond the first approval page", async () => {
  const fetcher = vi.fn().mockImplementation(async (url) => {
    const offset = Number(new URL(url, "http://app.test").searchParams.get("offset"));
    return new Response(JSON.stringify({ approvals: [actionPreview({ action_id: offset ? "match" : "other", source_task_id: offset ? "source-1" : "source-2" })], total: 2, limit: 1, offset }));
  });
  vi.stubGlobal("fetch", fetcher);
  await expect(findSourceProposal("source-1", { userId: "alice", projectId: "project-1" })).resolves.toMatchObject({ action_id: "match" });
  expect(fetcher).toHaveBeenCalledTimes(2);
});

it("does not adopt another owner's preview and fails closed on missing owner source metadata", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ approvals: [actionPreview({ user_id: "bob", source_task_id: "source-1" })], total: 1, limit: 100, offset: 0 }))));
  await expect(findSourceProposal("source-1", { userId: "alice", projectId: "project-1" })).resolves.toBeNull();
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ approvals: [actionPreview()], total: 1, limit: 100, offset: 0 }))));
  await expect(findSourceProposal("source-1", { userId: "alice", projectId: "project-1" })).rejects.toMatchObject({ status: 409 });
});

it("blocks new intent creation if a supposedly incomplete page makes no progress", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ approvals: [], total: 1, limit: 100, offset: 0 }))));
  await expect(findSourceProposal("source-1", { userId: "alice", projectId: "project-1" })).rejects.toMatchObject({ status: 409 });
});

it("rejects shrinking totals between pages before concluding that a source proposal is absent", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ approvals: [actionPreview({ source_task_id: "different" })], total: 2, limit: 1, offset: 0 })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ approvals: [], total: 1, limit: 1, offset: 1 })));
  vi.stubGlobal("fetch", fetcher);
  await expect(findSourceProposal("source-1", { userId: "alice", projectId: "project-1" })).rejects.toMatchObject({ status: 409 });
});

it("rejects repeated action rows when offset pages move while new proposals arrive", async () => {
  const row = actionPreview({ source_task_id: "different" });
  const fetcher = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ approvals: [row], total: 2, limit: 1, offset: 0 })))
    .mockResolvedValueOnce(new Response(JSON.stringify({ approvals: [row], total: 2, limit: 1, offset: 1 })));
  vi.stubGlobal("fetch", fetcher);
  await expect(findSourceProposal("source-1", { userId: "alice", projectId: "project-1" })).rejects.toMatchObject({ status: 409 });
});
