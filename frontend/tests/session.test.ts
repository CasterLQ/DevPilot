// @vitest-environment node
import { afterEach, expect, it, vi } from "vitest";
import { forwardSessionCookies, isSameOriginRequest, sessionCookieHeader } from "@/lib/server/session";
afterEach(() => vi.unstubAllEnvs());
it("forwards only the Java session and scopes all returned session cookies to the frontend", () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  expect(sessionCookieHeader(new Request("https://app.test", { headers: { Cookie: "private=ignore; SESSION=opaque; devpilot_session=retired" } }))).toBe("SESSION=opaque");
  const upstream = new Response(null, { headers: { "Set-Cookie": "SESSION=rotated; Path=/api; Domain=internal; HttpOnly; SameSite=Lax" } });
  const headers = new Headers(); forwardSessionCookies(upstream, headers);
  expect(headers.get("set-cookie")).toBe("SESSION=rotated; Path=/; HttpOnly; SameSite=Strict; Secure");
});
it("checks the configured frontend origin", () => {
  vi.stubEnv("APP_ORIGIN", "https://app.test");
  expect(isSameOriginRequest(new Request("http://internal", { headers: { Origin: "https://app.test" } }))).toBe(true);
  expect(isSameOriginRequest(new Request("https://app.test", { headers: { Origin: "https://other.test" } }))).toBe(false);
});
