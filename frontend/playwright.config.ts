import { defineConfig } from "@playwright/test";
import { randomBytes, randomUUID } from "node:crypto";
import path from "node:path";

const frontendRoot = import.meta.dirname;
const stateDir = process.env.DEVPILOT_E2E_STATE ?? path.resolve(frontendRoot, "../artifacts/frontend-p41-e2e", randomUUID());
process.env.DEVPILOT_E2E_STATE = stateDir;

export default defineConfig({
  testDir: "./e2e", fullyParallel: false, workers: 1, timeout: 60_000,
  expect: { timeout: 15_000 }, retries: 0,
  outputDir: "test-results/p41",
  reporter: [["list"], ["json", { outputFile: "test-results/p41-results.json" }]],
  globalTeardown: "./e2e/support/teardown.ts",
  use: { baseURL: "http://127.0.0.1:3100", browserName: "chromium", viewport: { width: 1440, height: 1000 }, trace: "off", screenshot: "only-on-failure" },
  webServer: [
    { command: '"../backend/.venv/Scripts/python.exe" e2e/support/backend.py --port 7791', cwd: frontendRoot, url: "http://127.0.0.1:7791/health", reuseExistingServer: false, timeout: 120_000, env: { DEVPILOT_E2E_STATE: stateDir } },
    { command: "pnpm exec next dev --hostname 127.0.0.1 --port 3100", cwd: frontendRoot, url: "http://127.0.0.1:3100/login", reuseExistingServer: false, timeout: 120_000,
      env: { NODE_ENV: "development", BACKEND_INTERNAL_URL: "http://127.0.0.1:7791", APP_ORIGIN: "http://127.0.0.1:3100", AUTH_SECRET: randomBytes(32).toString("hex"), WEB_SESSION_DB: path.join(stateDir, "web-sessions.db"), DEVPILOT_NEXT_DIST_DIR: ".next-e2e" },
    },
  ],
});
