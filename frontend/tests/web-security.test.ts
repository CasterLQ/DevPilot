// @vitest-environment node
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createWebSession, readWebSession, revokeWebSession, consumeRateLimit } from "@/lib/server/web-session-store";
import { loginRateLimit, writeRateLimit } from "@/lib/server/rate-limit";

let directory: string;
beforeEach(() => {
  directory = mkdtempSync(join(tmpdir(), "devpilot-web-security-"));
  vi.stubEnv("WEB_SESSION_DB", join(directory, "sessions.db"));
  vi.stubEnv("AUTH_SECRET", "ab".repeat(32));
});
afterEach(() => { vi.unstubAllEnvs(); rmSync(directory, { recursive: true, force: true }); });

it("stores encrypted bearer data behind an opaque id and persists across connections", () => {
  const session = { token: "private-synthetic-bearer", expiresAt: Date.now() + 60_000, userId: "alice" };
  const id = createWebSession(session);
  expect(id).toMatch(/^[a-f0-9]{64}$/);
  expect(readWebSession(id)).toEqual(session);
  expect(readFileSync(join(directory, "sessions.db")).includes(Buffer.from(session.token))).toBe(false);
  expect(readWebSession("fabricated")).toBeNull();
});
it("revokes rotated and logged-out session ids and rejects expired sessions", () => {
  const session = { token: "synthetic", expiresAt: Date.now() + 60_000 };
  const first = createWebSession(session);
  const next = createWebSession(session, first);
  expect(readWebSession(first)).toBeNull();
  expect(readWebSession(next)).toEqual(session);
  revokeWebSession(next);
  expect(readWebSession(next)).toBeNull();
  expect(readWebSession(createWebSession({ ...session, expiresAt: Date.now() - 1 }))).toBeNull();
});
it("shares bounded fixed-window counters in SQLite and resets at the boundary", () => {
  expect(consumeRateLimit("login", "source", 2, 1000, 1000).allowed).toBe(true);
  expect(consumeRateLimit("login", "source", 2, 1000, 1001).allowed).toBe(true);
  expect(consumeRateLimit("login", "source", 2, 1000, 1002)).toEqual({ allowed: false, retryAfter: 1 });
  expect(consumeRateLimit("login", "different", 2, 1000, 1002).allowed).toBe(true);
  expect(consumeRateLimit("login", "source", 2, 1000, 2000).allowed).toBe(true);
});
it("uses configured quotas and ignores spoofed source headers outside a trusted proxy", () => {
  vi.stubEnv("WEB_RATE_LIMITS", "on");
  vi.stubEnv("WEB_LOGIN_LIMIT", "1");
  vi.stubEnv("WEB_WRITE_LIMIT", "1");
  vi.stubEnv("TRUST_PROXY_HEADERS", "false");
  const request = (ip: string) => new Request("https://app.test/api/session", { headers: { "x-real-ip": ip } });
  expect(loginRateLimit(request("192.0.2.1")).allowed).toBe(true);
  expect(loginRateLimit(request("192.0.2.2")).allowed).toBe(false);
  vi.stubEnv("TRUST_PROXY_HEADERS", "true");
  expect(loginRateLimit(request("192.0.2.2")).allowed).toBe(true);
  const session = { userId: "alice", token: "synthetic", expiresAt: Date.now() + 1000 };
  expect(writeRateLimit(session).allowed).toBe(true);
  expect(writeRateLimit({ ...session, token: "rotated" }).allowed).toBe(false);
});
