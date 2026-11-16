import { defineConfig } from "@playwright/test";
import { randomBytes, randomUUID } from "node:crypto";
import { cpSync } from "node:fs";
import path from "node:path";

const root = import.meta.dirname;
// Standalone output intentionally omits public and static assets.
for (const [source, target] of [["public", ".next/standalone/public"], [".next/static", ".next/standalone/.next/static"]]) {
  cpSync(path.join(root, source), path.join(root, target), { recursive: true, force: true });
}
const state = process.env.DEVPILOT_E2E_STATE ?? path.resolve(root, "../artifacts/deployment-frontend/production", randomUUID());
process.env.DEVPILOT_E2E_STATE = state;
const env = { NODE_ENV: "production", BACKEND_INTERNAL_URL: "http://127.0.0.1:7791", APP_ORIGIN: "https://localhost:9443", AUTH_SECRET: randomBytes(32).toString("hex"), AUTH_SECRET_FILE: "", WEB_SESSION_DB: path.join(state, "web-session.db"), TRUST_PROXY_HEADERS: "true" };

export default defineConfig({
  testDir: "./e2e-production", workers: 1, retries: 0, timeout: 90_000,
  globalTeardown: "./e2e/support/teardown.ts",
  outputDir: "test-results/production", reporter: [["list"]],
  use: { baseURL: "https://localhost:9443", browserName: "chromium", ignoreHTTPSErrors: true, trace: "off", screenshot: "only-on-failure" },
  webServer: [
    { command: '"../backend/.venv/Scripts/python.exe" e2e/support/backend.py --port 7791', cwd: root, url: "http://127.0.0.1:7791/health", timeout: 120_000, env: { DEVPILOT_E2E_STATE: state } },
    ...[3090, 3091].map((port) => ({ command: "node .next/standalone/server.js", cwd: root, url: `http://127.0.0.1:${port}/api/ready`, timeout: 120_000, env: { ...env, PORT: String(port), HOSTNAME: "127.0.0.1" } })),
    { command: "node e2e-production/support/tls-proxy.mjs", cwd: root, url: "https://localhost:9443/api/health", ignoreHTTPSErrors: true, timeout: 30_000 },
  ],
});
