// @vitest-environment node
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, it, vi } from "vitest";
import { consumeRateLimit } from "@/lib/server/rate-limit-store";
it("retains persistent frontend throttle counters across connections", () => {
  const directory = mkdtempSync(join(tmpdir(), "devpilot-rate-"));
  vi.stubEnv("WEB_RATE_LIMIT_DB", join(directory, "counters.db"));
  try {
    expect(consumeRateLimit("login", "subject", 1, 1000, 1000).allowed).toBe(true);
    expect(consumeRateLimit("login", "subject", 1, 1000, 1001).allowed).toBe(false);
    expect(consumeRateLimit("login", "subject", 1, 1000, 2000).allowed).toBe(true);
  } finally { vi.unstubAllEnvs(); rmSync(directory, { recursive: true, force: true }); }
});
