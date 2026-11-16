import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

async function login(page: Page, user: string) {
  const credentials = JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8"));
  await page.goto("/login");
  await page.evaluate((value) => { (document.getElementById("access-token") as HTMLInputElement).value = value; }, credentials[user]);
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
}

test("light and dark persist; actual identity, starter drafts and narrow layouts remain usable", async ({ page }, info) => {
  const errors: string[] = [];
  const taskWrites: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => { if (request.method() === "POST" && /\/devpilot\/tasks(?:\?|$)/.test(request.url())) taskWrites.push(request.url()); });
  await page.goto("/login");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByRole("button", { name: "切换为深色主题" }).click();
  await page.getByRole("button", { name: "切换为浅色主题" }).click();
  await page.screenshot({ path: info.outputPath("login-light.png"), animations: "disabled", caret: "initial" });
  for (const width of [768, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await expect(page.getByRole("button", { name: "切换为深色主题" })).toBeVisible();
  }
  await page.getByRole("button", { name: "切换为深色主题" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: info.outputPath("login-dark.png"), animations: "disabled", caret: "initial" });
  await login(page, "analytics-alice");
  await expect(page.getByRole("region", { name: "工作空间使用指南" })).toBeVisible();
  await page.getByRole("button", { name: "切换为浅色主题" }).click();
  await expect(page.getByTestId("dashboard-total")).toHaveText("0");
  await page.screenshot({ path: info.outputPath("dashboard-light.png"), animations: "disabled" });
  await page.locator(".starter-card").filter({ hasText: "仓库风险分析" }).click();
  expect(await page.getByLabel("研发任务内容").inputValue()).toContain("最近");
  await page.getByLabel("研发任务内容").fill("我的具体约束");
  await page.getByRole("button", { name: "填入可靠性审查" }).click();
  expect(await page.getByLabel("研发任务内容").inputValue()).toContain("我的具体约束");
  expect(taskWrites).toEqual([]);
  await page.screenshot({ path: info.outputPath("workspace-light.png"), animations: "disabled" });
  await page.goto("/settings");
  await expect(page.locator(".settings-account")).toContainText("analytics-alice");
  await expect(page.locator(".settings-projects")).toContainText("研发成员");
  await page.getByRole("button", { name: "深色主题", exact: false }).filter({ hasText: "低光" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.screenshot({ path: info.outputPath("settings-dark.png"), animations: "disabled" });
  await page.getByRole("button", { name: "浅色主题", exact: false }).filter({ hasText: "日间" }).click();
  for (const route of ["dashboard", "workspace", "settings", "knowledge", "memory", "approvals", "mcp", "tasks", "observability"]) {
    await page.goto(`/${route}`);
    await page.setViewportSize({ width: 320, height: 900 });
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), route).toBe(true);
    await expect(page.getByRole("button", { name: "切换为深色主题" })).toBeVisible();
  }
  await page.goto("/dashboard");
  await expect(page.getByTestId("dashboard-total")).toHaveText("0");
  await page.screenshot({ path: info.outputPath("dashboard-mobile-light.png"), animations: "disabled", fullPage: true });
  expect(taskWrites).toEqual([]);
  expect(errors).toEqual([]);
});

test("viewer gets real browsing guidance without task starter links", async ({ page }) => {
  await login(page, "b2-mcp-viewer");
  await expect(page.locator(".starter-card")).toContainText("浏览我的任务");
  await expect(page.locator('a[href*="starter="]')).toHaveCount(0);
});
