import { createHash, randomBytes } from "node:crypto";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";
import { decryptSession, encryptSession, validateSessionSecret, type BackendSession } from "./session";

function digest(value: string) { return createHash("sha256").update(value).digest("hex"); }
function validId(value: string | undefined): value is string { return Boolean(value && /^[a-f0-9]{64}$/.test(value)); }

function withStore<T>(operation: (db: DatabaseSync) => T): T {
  const path = resolve(process.env.WEB_SESSION_DB ?? ".data/web-sessions.db");
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const db = new DatabaseSync(path);
  try {
    db.exec(`PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS web_sessions (id_hash TEXT PRIMARY KEY, payload TEXT NOT NULL, expires_at INTEGER NOT NULL);
      CREATE TABLE IF NOT EXISTS web_rate_limits (id_hash TEXT PRIMARY KEY, window_start INTEGER NOT NULL, hits INTEGER NOT NULL, expires_at INTEGER NOT NULL);`);
    return operation(db);
  } finally { db.close(); }
}

export function checkWebSessionStore() {
  validateSessionSecret();
  withStore((db) => db.prepare("SELECT 1").get());
}

export function createWebSession(session: BackendSession, previousId?: string) {
  const id = randomBytes(32).toString("hex");
  const payload = encryptSession(session);
  return withStore((db) => {
    db.exec("BEGIN IMMEDIATE");
    try {
      db.prepare("DELETE FROM web_sessions WHERE expires_at <= ?").run(Date.now());
      if (validId(previousId)) db.prepare("DELETE FROM web_sessions WHERE id_hash = ?").run(digest(previousId));
      db.prepare("INSERT INTO web_sessions VALUES (?, ?, ?)").run(digest(id), payload, session.expiresAt);
      db.exec("COMMIT");
      return id;
    } catch (error) { db.exec("ROLLBACK"); throw error; }
  });
}

export function readWebSession(id: string | undefined): BackendSession | null {
  if (!validId(id)) return null;
  return withStore((db) => {
    const row = db.prepare("SELECT payload, expires_at FROM web_sessions WHERE id_hash = ?").get(digest(id));
    if (!row) return null;
    const session = Number(row.expires_at) > Date.now() ? decryptSession(String(row.payload)) : null;
    if (!session) db.prepare("DELETE FROM web_sessions WHERE id_hash = ?").run(digest(id));
    return session;
  });
}

export function revokeWebSession(id: string | undefined) {
  if (validId(id)) withStore((db) => db.prepare("DELETE FROM web_sessions WHERE id_hash = ?").run(digest(id)));
}

export function consumeRateLimit(category: string, subject: string, limit: number, windowMs: number, now = Date.now()) {
  if (!Number.isSafeInteger(limit) || limit < 1 || !Number.isSafeInteger(windowMs) || windowMs < 1) throw new Error("Invalid rate limit configuration");
  const start = Math.floor(now / windowMs) * windowMs;
  return withStore((db) => {
    db.prepare("DELETE FROM web_rate_limits WHERE expires_at <= ?").run(now);
    const row = db.prepare(`INSERT INTO web_rate_limits VALUES (?, ?, 1, ?)
      ON CONFLICT(id_hash) DO UPDATE SET
        hits=CASE WHEN window_start=excluded.window_start THEN hits+1 ELSE 1 END,
        window_start=excluded.window_start, expires_at=excluded.expires_at
      RETURNING hits`).get(digest(`${category}:${subject}`), start, start + windowMs);
    return { allowed: Number(row?.hits) <= limit, retryAfter: Math.max(1, Math.ceil((start + windowMs - now) / 1000)) };
  });
}
