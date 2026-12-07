// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";
import { POST, DELETE } from "@/app/api/session/route";
vi.mock("@/lib/server/rate-limit", () => ({ loginRateLimit: () => ({ allowed: true }) }));
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });
it("exchanges a native login form for a Java cookie without retaining the Bearer", async () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  const fetch = vi.fn().mockResolvedValue(new Response("{}", { headers: { "Set-Cookie": "SESSION=java-id; Path=/; HttpOnly" } }));
  vi.stubGlobal("fetch", fetch);
  const response = await POST(new Request("http://internal/api/session", { method: "POST", headers: { Origin: "https://app.test", Cookie: "SESSION=old" }, body: new URLSearchParams({ token: "test-only-bearer" }) }));
  expect(String(fetch.mock.calls[0][0])).toContain("/api/v1/auth/session");
  expect(fetch.mock.calls[0][1].headers.get("Authorization")).toBe("Bearer test-only-bearer");
  expect(fetch.mock.calls[0][1].headers.get("Cookie")).toBe("SESSION=old");
  expect(response.headers.get("location")).toBe("https://app.test/dashboard");
  expect(response.headers.get("set-cookie")).toContain("SESSION=java-id");
  expect(response.headers.get("set-cookie")).not.toContain("bearer");
});
it("logs out through Java with the session CSRF token, and keeps failures visible", async () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  const fetch = vi.fn().mockResolvedValueOnce(new Response(null, { status: 204 })).mockResolvedValueOnce(new Response(null, { status: 503 }));
  vi.stubGlobal("fetch", fetch);
  const request = () => new Request("https://app.test/api/session", { method: "DELETE", headers: { Origin: "https://app.test", Cookie: "SESSION=java-id", "X-CSRF-TOKEN": "csrf" } });
  const response = await DELETE(request());
  expect(response.status).toBe(200);
  expect(fetch.mock.calls[0][1].headers.get("X-CSRF-TOKEN")).toBe("csrf");
  expect(response.headers.get("set-cookie")).toContain("Max-Age=0");
  const failure = await DELETE(request());
  expect(failure.status).toBe(503);
  expect(failure.headers.get("set-cookie")).toBeNull();
});
