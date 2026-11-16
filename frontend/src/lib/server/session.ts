import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";

export const SESSION_COOKIE = "devpilot_session";
export const SESSION_MAX_AGE_SECONDS = 60 * 60 * 8;

export type BackendSession = { token: string; expiresAt: number; userId?: string };

function encryptionKey() {
  const secret = process.env.AUTH_SECRET_FILE ? readFileSync(process.env.AUTH_SECRET_FILE, "utf8").trim() : process.env.AUTH_SECRET;
  if (!secret || !/^[a-f0-9]{64}$/i.test(secret)) {
    throw new Error("AUTH_SECRET must be a 32-byte hexadecimal value");
  }
  return Buffer.from(secret, "hex");
}

export function validateSessionSecret() { encryptionKey(); }

export function encryptSession(session: BackendSession) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", encryptionKey(), iv);
  const ciphertext = Buffer.concat([
    cipher.update(JSON.stringify(session), "utf8"),
    cipher.final(),
  ]);
  return Buffer.concat([iv, cipher.getAuthTag(), ciphertext]).toString("base64url");
}

export function decryptSession(value: string | undefined): BackendSession | null {
  if (!value || value.length > 4096) return null;
  try {
    const encoded = Buffer.from(value, "base64url");
    if (encoded.length < 29) return null;
    const decipher = createDecipheriv("aes-256-gcm", encryptionKey(), encoded.subarray(0, 12));
    decipher.setAuthTag(encoded.subarray(12, 28));
    const plain = Buffer.concat([
      decipher.update(encoded.subarray(28)),
      decipher.final(),
    ]).toString("utf8");
    const session = JSON.parse(plain) as Partial<BackendSession>;
    if (
      typeof session.token !== "string" ||
      !session.token ||
      session.token.length > 1024 ||
      typeof session.expiresAt !== "number" ||
      session.expiresAt <= Date.now()
    ) return null;
    return session as BackendSession;
  } catch {
    return null;
  }
}

export function backendUrl(path: string) {
  const base = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:7777";
  return new URL(path, base.endsWith("/") ? base : `${base}/`);
}

export function isSameOriginRequest(request: Request) {
  const origin = request.headers.get("origin");
  const configuredOrigin = process.env.APP_ORIGIN;
  let expectedOrigin: string;
  try {
    if (!configuredOrigin && process.env.NODE_ENV === "production") return false;
    expectedOrigin = configuredOrigin ? new URL(configuredOrigin).origin : new URL(request.url).origin;
  } catch {
    return false;
  }
  return origin === expectedOrigin;
}

export function sessionCookieOptions() {
  return {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "strict" as const,
    path: "/",
    maxAge: SESSION_MAX_AGE_SECONDS,
  };
}
