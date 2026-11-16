import { test, expect } from "@playwright/test";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "../..");
// Private token is captured in memory only; no traces, credential screenshots or arguments.
const credentials = JSON.parse(execFileSync("python", [path.join(root, "artifacts/cloud-deployment/remote.py"), "--command", "cat /home/lq/apps/devpilot/shared/secrets/initial-credentials.json"], { encoding: "utf8" }));
const stateFile = path.join(root, "artifacts/theme-content/cloud-content-state.json");
const state = existsSync(stateFile) ? JSON.parse(readFileSync(stateFile, "utf8")) : {};
const save = () => writeFileSync(stateFile, JSON.stringify(state, null, 2));

test("live persistent themes, real report, onboarding and safely published product guides", async ({ page, context }, info) => {
  const errors: string[] = [];
  const taskWrites: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => { if (request.method() === "POST" && /\/devpilot\/tasks(?:\?|$)/.test(request.url())) taskWrites.push(request.url()); });
  await context.addInitScript(() => {
    new PerformanceObserver((list) => {
      if (list.getEntries().some((entry) => entry.name === "first-contentful-paint"))
        (window as unknown as Record<string, unknown>).__paintTheme = document.documentElement.dataset.theme;
    }).observe({ type: "paint", buffered: true });
  });
  const response = await page.goto("/login");
  const csp = response!.headers()["content-security-policy"];
  const scriptPolicy = csp.split(";").find((part) => part.trim().startsWith("script-src"))!;
  expect(scriptPolicy).toContain("'strict-dynamic'");
  expect(scriptPolicy).not.toContain("'unsafe-inline'");
  const nonce = await page.locator("head script").evaluateAll((scripts) => (scripts.find((script) => script.textContent?.startsWith('(()=>{let theme="light"')) as HTMLScriptElement | undefined)?.nonce);
  expect(nonce).toBeTruthy();
  expect(scriptPolicy).toContain(`'nonce-${nonce}'`);
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "切换为深色主题" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect.poll(() => page.evaluate(() => (window as unknown as Record<string, unknown>).__paintTheme)).toBe("dark");
  await page.getByRole("button", { name: "切换为浅色主题" }).click();
  await page.screenshot({ path: info.outputPath("live-login-light.png"), animations: "disabled", caret: "initial" });
  await page.evaluate((value) => { (document.getElementById("access-token") as HTMLInputElement).value = value; }, credentials["devpilot-owner"].token);
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await expect(page.getByRole("region", { name: "工作空间使用指南" })).toBeVisible();
  const before = await (await context.request.get("/api/proxy/devpilot/tasks?project_id=default&limit=20")).json();
  await expect(page.getByTestId("dashboard-total")).toHaveText(String(before.total));
  await page.screenshot({ path: info.outputPath("live-dashboard-light.png"), animations: "disabled" });
  await page.locator(".starter-card").filter({ hasText: "仓库风险分析" }).click();
  expect(await page.getByLabel("研发任务内容").inputValue()).toContain("最近");
  await page.getByLabel("研发任务内容").fill("只整理草稿，不执行");
  await page.getByRole("button", { name: "填入项目知识梳理" }).click();
  expect(await page.getByLabel("研发任务内容").inputValue()).toContain("只整理草稿，不执行");
  expect(taskWrites).toEqual([]);

  await page.goto("/workspace?project=default&task=deecfdab-3e32-4039-b10b-d649ad7294e6");
  await expect(page.getByRole("button", { name: "复制报告" })).toBeVisible();
  await page.getByText("查看结构化结果", { exact: true }).click();
  const report = page.locator(".message-assistant .report-text").first();
  await expect(report).toBeVisible();
  await page.screenshot({ path: info.outputPath("live-report-light.png"), animations: "disabled" });
  await page.getByRole("button", { name: "切换为深色主题" }).click();
  await page.screenshot({ path: info.outputPath("live-report-dark.png"), animations: "disabled" });

  // Add only these two real guides. A conflicting filename/content is never overwritten.
  for (const [source, filename] of [["docs/USER_GUIDE.md", "devpilot-user-guide.md"], ["docs/PROJECT_OVERVIEW.md", "devpilot-product-overview.md"]]) {
    const content = readFileSync(path.join(root, source), "utf8");
    const digest = createHash("sha256").update(content).digest("hex");
    const url = `/api/proxy/devpilot/knowledge/documents?project_id=default&q=${encodeURIComponent(filename)}&limit=20`;
    const listing = await context.request.get(url);
    expect(listing.ok()).toBe(true);
    const existing = (await listing.json()).documents.find((document: { filename: string }) => document.filename === filename);
    if (existing) {
      expect(existing.content_hash, `refuse to replace ${filename}`).toBe(digest);
      state[filename] = { id: existing.id, hash: digest, confirmed: true }; save();
      continue;
    }
    expect(state[filename]?.intent, `previous uncertain upload requires GET reconciliation: ${filename}`).toBeFalsy();
    state[filename] = { intent: true, hash: digest }; save();
    const upload = await context.request.post("/api/proxy/devpilot/knowledge/documents", { headers: { Origin: "https://devpilot.lqtoday.top" }, data: { project_id: "default", filename, content } });
    expect(upload.ok()).toBe(true);
    const document = await upload.json();
    expect(document.content_hash).toBe(digest);
    state[filename] = { id: document.id, hash: digest, confirmed: true }; save();
  }
  const indexUrl = "/api/proxy/devpilot/knowledge/index?project_id=default";
  const index = await (await context.request.get(indexUrl)).json();
  if (index.index_status !== "ready" && !["running", "queued"].includes(index.job?.status)) {
    expect(state.indexRequested, "uncertain reindex must be reconciled rather than repeated").toBeFalsy();
    state.indexRequested = true; save();
    const started = await context.request.post("/api/proxy/devpilot/knowledge/reindex", { headers: { Origin: "https://devpilot.lqtoday.top" }, data: { project_id: "default" } });
    state.indexHttpStatus = started.status(); save();
    expect([200, 202, 502, 503, 504]).toContain(started.status());
  }
  await expect.poll(async () => (await (await context.request.get(indexUrl)).json()).index_status, { timeout: 150_000, intervals: [2000, 4000] }).toBe("ready");
  state.indexReady = true; save();
  await page.goto("/knowledge");
  await expect(page.getByRole("heading", { name: "devpilot-user-guide.md", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "devpilot-product-overview.md", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "重建项目索引", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.screenshot({ path: info.outputPath("live-dialog-dark.png"), animations: "disabled" });
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await page.getByRole("button", { name: "切换为浅色主题" }).click();
  await page.getByRole("button", { name: "重建项目索引", exact: true }).click();
  await page.screenshot({ path: info.outputPath("live-dialog-light.png"), animations: "disabled" });
  await page.getByRole("button", { name: "返回", exact: true }).click();
  await page.getByLabel("检索问题").fill("DevPilot 工作空间使用指南 浅色 深色 任务模板");
  const searchResponse = page.waitForResponse((response) => response.url().includes("/knowledge/search") && response.request().method() === "POST", { timeout: 30_000 });
  await page.getByRole("button", { name: "检索测试", exact: true }).click();
  expect((await searchResponse).ok()).toBe(true);
  await expect(page.locator(".knowledge-result").first()).toBeVisible({ timeout: 10_000 });
  await page.locator(".knowledge-result").first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("live-knowledge-light.png"), animations: "disabled" });
  await page.goto("/settings");
  await expect(page.locator(".settings-account")).toContainText("devpilot-owner");
  await expect(page.locator(".settings-projects")).toContainText("研发成员");
  for (const route of ["dashboard", "workspace", "settings", "knowledge"]) {
    await page.goto(`/${route}`);
    await page.setViewportSize({ width: 320, height: 900 });
    if (route === "dashboard") await expect(page.getByTestId("dashboard-total")).toHaveText(String(before.total));
    if (route === "workspace") await expect(page.getByLabel("研发任务内容")).toBeVisible();
    if (route === "settings") await expect(page.locator(".settings-account")).toContainText("devpilot-owner");
    if (route === "knowledge") await expect(page.getByRole("heading", { name: "devpilot-user-guide.md", exact: true })).toBeVisible();
    await page.evaluate(() => document.fonts.ready.then(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))));
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), route).toBe(true);
    await expect(page.getByRole("button", { name: "切换为深色主题" })).toBeVisible();
  }
  await page.goto("/dashboard");
  await expect(page.getByTestId("dashboard-total")).toHaveText(String(before.total));
  await page.screenshot({ path: info.outputPath("live-dashboard-mobile-light.png"), animations: "disabled", fullPage: true });
  const after = await (await context.request.get("/api/proxy/devpilot/tasks?project_id=default&limit=20")).json();
  expect(after.total).toBe(before.total);
  expect(taskWrites).toEqual([]);
  expect(errors).toEqual([]);
});
