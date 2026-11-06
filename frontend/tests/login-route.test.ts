import { afterEach, expect, it, vi } from "vitest";
import { POST } from "@/app/api/session/route";

afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

it("accepts the login page's native URL-encoded form and sets an HttpOnly session", async () => {
  vi.stubEnv("AUTH_SECRET", "23".repeat(32));
  vi.stubEnv("APP_ORIGIN", "http://app.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ user_id: "alice", projects: [] }))));
  const response = await POST(new Request("http://app.test/api/session", { method: "POST", headers: { Origin: "http://app.test" }, body: new URLSearchParams({ token: "test-only-token" }) }));
  expect(response.headers.get("location")).toBe("http://app.test/dashboard");
  expect(response.headers.get("set-cookie")).toContain("HttpOnly");
});

it("uses the configured public origin for redirects when the internal request host differs", async () => {
  vi.stubEnv("AUTH_SECRET", "23".repeat(32));
  vi.stubEnv("APP_ORIGIN", "http://127.0.0.1:3100");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ user_id: "alice", projects: [] }))));
  const response = await POST(new Request("http://localhost:3100/api/session", { method: "POST", headers: { Origin: "http://127.0.0.1:3100" }, body: new URLSearchParams({ token: "test-only-token" }) }));
  expect(response.headers.get("location")).toBe("http://127.0.0.1:3100/dashboard");
});
