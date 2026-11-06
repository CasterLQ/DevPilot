import { afterEach, describe, expect, it } from "vitest";

import { decryptSession, encryptSession, isSameOriginRequest, sessionCookieOptions } from "@/lib/server/session";

const originalSecret = process.env.AUTH_SECRET;

afterEach(() => {
  if (originalSecret === undefined) delete process.env.AUTH_SECRET;
  else process.env.AUTH_SECRET = originalSecret;
});

describe("server session", () => {
  it("encrypts bearer data and rejects modified or expired cookies", () => {
    process.env.AUTH_SECRET = "11".repeat(32);
    const token = "high-entropy-backend-token";
    const cookie = encryptSession({ token, expiresAt: Date.now() + 60_000 });

    expect(cookie).not.toContain(token);
    expect(decryptSession(cookie)?.token).toBe(token);
    expect(decryptSession(`${cookie.slice(0, -2)}xx`)).toBeNull();
    expect(decryptSession(encryptSession({ token, expiresAt: Date.now() - 1 }))).toBeNull();
  });

  it("rejects missing and foreign origins on writes and uses HttpOnly cookies", () => {
    expect(isSameOriginRequest(new Request("https://devpilot.test/api/session", { headers: { Origin: "https://attacker.test" } }))).toBe(false);
    expect(isSameOriginRequest(new Request("https://devpilot.test/api/session"))).toBe(false);
    expect(isSameOriginRequest(new Request("https://devpilot.test/api/session", { headers: { Origin: "https://devpilot.test" } }))).toBe(true);
    expect(sessionCookieOptions()).toMatchObject({ httpOnly: true, sameSite: "strict", path: "/" });
  });

  it("uses APP_ORIGIN instead of trusting a forwarded request host", () => {
    const originalOrigin = process.env.APP_ORIGIN;
    process.env.APP_ORIGIN = "https://devpilot.example.com";
    expect(isSameOriginRequest(new Request("https://attacker.test/api/session", {
      headers: { Origin: "https://attacker.test" },
    }))).toBe(false);
    expect(isSameOriginRequest(new Request("https://attacker.test/api/session", {
      headers: { Origin: "https://devpilot.example.com" },
    }))).toBe(true);
    if (originalOrigin === undefined) delete process.env.APP_ORIGIN;
    else process.env.APP_ORIGIN = originalOrigin;
  });
});
