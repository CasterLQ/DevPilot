import { createHash } from "node:crypto";
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { DatabaseSync } from "node:sqlite";

function digest(value: string) { return createHash("sha256").update(value).digest("hex"); }
function withStore<T>(operation: (db: DatabaseSync) => T): T {
  const path = resolve(/* turbopackIgnore: true */ process.env.WEB_RATE_LIMIT_DB ?? ".data/rate-limits.db");
  mkdirSync(dirname(path), { recursive: true, mode: 0o700 });
  const db = new DatabaseSync(path);
  try {
    db.exec(`PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL;
      CREATE TABLE IF NOT EXISTS web_rate_limits (id_hash TEXT PRIMARY KEY, window_start INTEGER NOT NULL, hits INTEGER NOT NULL, expires_at INTEGER NOT NULL);`);
    return operation(db);
  } finally { db.close(); }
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
