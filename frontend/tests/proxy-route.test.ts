// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";
vi.mock("@/lib/server/rate-limit", () => ({ writeRateLimit: () => ({ allowed: true }) }));
import { GET, POST, PUT } from "@/app/api/proxy/[...path]/route";
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });
const context = (path: string) => ({ params: Promise.resolve({ path: path.split("/") }) });
const headers = { Cookie: "SESSION=java-id", Origin: "https://app.test" };
it("forwards a three-MiB escaped upload while other writes retain their body limit", async () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  const fetcher = vi.fn().mockResolvedValue(new Response("{}", { status: 202 }));
  vi.stubGlobal("fetch", fetcher);
  const body = JSON.stringify({ project_id: "p1", filename: "large.md", content: '"\\\n'.repeat(1048576) });
  const make = () => new Request("https://app.test/api/proxy/v1/knowledge/documents", {
    method: "POST", headers: { ...headers, "Content-Type": "application/json", "X-CSRF-TOKEN": "csrf" }, body,
  });
  expect((await POST(make(), context("v1/knowledge/documents"))).status).toBe(202);
  expect((await POST(make(), context("v1/memory"))).status).toBe(413);
  expect(fetcher).toHaveBeenCalledTimes(1);
});
it("proxies Java SSE with cursor and cookie and translates Location to the BFF", async () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  const fetch = vi.fn().mockResolvedValue(new Response("event: task.event\nid: e1\ndata: {}\n\n", { headers: { "Content-Type": "text/event-stream", Location: "/api/v1/tasks/t1", "Set-Cookie": "SESSION=rotated; Path=/" } }));
  vi.stubGlobal("fetch", fetch);
  const response = await GET(new Request("https://app.test/api/proxy/v1/tasks/t1/stream", { headers: { ...headers, "Last-Event-ID": "e0" } }), context("v1/tasks/t1/stream"));
  expect(String(fetch.mock.calls[0][0])).toContain("/api/v1/tasks/t1/stream");
  expect(fetch.mock.calls[0][1].headers.get("Cookie")).toBe("SESSION=java-id");
  expect(fetch.mock.calls[0][1].headers.get("Last-Event-ID")).toBe("e0");
  expect(fetch.mock.calls[0][1].headers.has("Authorization")).toBe(false);
  expect(response.headers.get("Location")).toBe("/api/proxy/v1/tasks/t1");
  expect(response.headers.get("set-cookie")).toContain("SESSION=rotated");
  expect(await response.text()).toContain("event: task.event");
});
it("requires origin, session and CSRF and blocks old or internal routes", async () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
  expect((await GET(new Request("https://app.test/api/proxy/v1/me"), context("v1/me"))).status).toBe(401);
  expect((await POST(new Request("https://app.test", { method: "POST", headers: { ...headers, Origin: "https://other.test" } }), context("v1/tasks"))).status).toBe(403);
  expect((await POST(new Request("https://app.test", { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: "{}" }), context("v1/tasks"))).status).toBe(403);
  for (const path of ["devpilot/tasks", "internal/v1/quota/reserve", "v1/integrations/github/webhook"]) expect((await GET(new Request("https://app.test", { headers }), context(path))).status).toBe(404);
  expect(fetch).not.toHaveBeenCalled();
});
it("forwards CSRF, idempotency and PUT while preserving safe machine errors", async () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: "VERSION_CONFLICT", secret: "not-public" }), { status: 409, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", fetch);
  const response = await PUT(new Request("https://app.test", { method: "PUT", headers: { ...headers, "Content-Type": "application/json", "X-CSRF-TOKEN": "csrf", "Idempotency-Key": "intent" }, body: "{}" }), context("v1/memory/m1"));
  expect(fetch.mock.calls[0][1].headers.get("X-CSRF-TOKEN")).toBe("csrf");
  expect(fetch.mock.calls[0][1].headers.get("Idempotency-Key")).toBe("intent");
  expect(response.status).toBe(409);
  expect(await response.json()).toEqual({ error: expect.any(String), code: "VERSION_CONFLICT" });
});
it("clears rejected sessions and omits upstream private error text", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response('private detail', { status: 401 })); vi.stubGlobal("fetch", fetch);
  const response = await GET(new Request("http://app.test", { headers: { Cookie: "SESSION=revoked" } }), context("v1/me"));
  expect(response.status).toBe(401);
  expect(response.headers.get("set-cookie")).toContain("Max-Age=0");
  expect(await response.text()).not.toContain("private detail");
});
