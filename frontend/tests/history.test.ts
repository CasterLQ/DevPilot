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
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ items: [{ session_id: "s1", title: "排查知识上传失败", created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 2 }], total: 22, limit: 8, offset: 16 })));
  const result = await listSessions("p1", "", 16);
  expect(result).toMatchObject({ available: true, page: { total: 22, offset: 16, items: [{ session_id: "s1", title: "排查知识上传失败" }] } });
});

it("derives a legacy conversation title from its first user message", async () => {
  const fetcher = vi.fn(async (url: string) => {
    if (url.includes("/conversations?")) return Response.json({ items: [{ session_id: "s1", created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 3 }], total: 1, limit: 8, offset: 0 });
    expect(url).toContain("session_id=s1");
    expect(url).toContain("offset=2");
    return Response.json({ items: [{ task_id: "t1", execution_id: "e1", session_id: "s1", goal: "请帮我排查知识库文档上传失败。之后再检查日志。", lifecycle: "SUCCEEDED", outcome: "completed", task_completed: true, attempt_no: 1, generation: 1, created_at: "2026-11-17T00:00:00Z", updated_at: "2026-11-17T00:00:01Z" }], total: 3, limit: 1, offset: 2 });
  });
  vi.stubGlobal("fetch", fetcher);
  expect((await listSessions("p1", "", 0)).page.items[0].title).toBe("排查知识库文档上传失败");
});

it("uses an available first message without requesting the task list", async () => {
  const fetcher = vi.fn(async () => Response.json({ items: [{ session_id: "s1", first_message: "请分析仓库中的权限隔离问题，重点检查跨用户访问与缓存清理", created_at: "2026-11-17T00:00:00Z", last_task_at: null, task_count: 2 }], total: 1, limit: 8, offset: 0 }));
  vi.stubGlobal("fetch", fetcher);
  const title = (await listSessions("p1", "", 0)).page.items[0].title;
  expect(title).toBe("分析仓库中的权限隔离问题，重点检查跨用户访问与缓…");
  expect(fetcher).toHaveBeenCalledTimes(1);
});
