import { createHash } from "node:crypto";
import { isIP } from "node:net";
import { consumeRateLimit } from "./web-session-store";
import type { BackendSession } from "./session";

function configuredLimit(name: string, fallback: number) {
  const value = Number(process.env[name] ?? fallback);
  return Number.isSafeInteger(value) && value >= 1 && value <= 100000 ? value : fallback;
}
function enabled() { return process.env.NODE_ENV === "production" || process.env.WEB_RATE_LIMITS === "on"; }

export function loginRateLimit(request: Request) {
  if (!enabled()) return { allowed: true, retryAfter: 0 };
  const candidate = process.env.TRUST_PROXY_HEADERS === "true" ? request.headers.get("x-real-ip") : null;
  const source = candidate && isIP(candidate) ? candidate : "direct";
  return consumeRateLimit("login", source, configuredLimit("WEB_LOGIN_LIMIT", 10), 15 * 60_000);
}

export function writeRateLimit(session: BackendSession) {
  if (!enabled()) return { allowed: true, retryAfter: 0 };
  const subject = session.userId ?? createHash("sha256").update(session.token).digest("hex");
  return consumeRateLimit("write", subject, configuredLimit("WEB_WRITE_LIMIT", 30), 60_000);
}
