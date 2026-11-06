import { afterEach, expect, it, vi } from "vitest";
import { listSessions } from "@/services/history";
afterEach(() => vi.unstubAllGlobals());

it("rejects history 404 as an access error with the implemented API", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 404 })));
  await expect(listSessions("p1", "", 0)).rejects.toMatchObject({ status: 404 });
});

it("does not disguise permission denial as an empty history", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 403 })));
  await expect(listSessions("p1", "", 0)).rejects.toMatchObject({ status: 403 });
});

it("validates server history and preserves pagination", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ items: [{ session_id: "s1", project_id: "p1", title: "分析", updated_at: 2, task_count: 2, last_task_id: "t2" }], total: 22, limit: 20, offset: 20 }))));
  const result = await listSessions("p1", "test", 20);
  expect(result).toMatchObject({ available: true, page: { total: 22, offset: 20, items: [{ session_id: "s1" }] } });
});
