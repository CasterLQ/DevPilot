import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e-cloud", workers: 1, retries: 0, timeout: 240_000,
  outputDir: "test-results/cloud", reporter: [["list"]],
  use: { baseURL: "https://devpilot.lqtoday.top", browserName: "chromium", trace: "off", screenshot: "only-on-failure" },
});
