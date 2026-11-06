import { test, expect, type Page, type APIRequestContext } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

test.use({ timezoneId: "Asia/Shanghai" });
function headers(user: string) {
  const credentials = JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8"));
  return { Authorization: `Bearer ${credentials[user]}` };
}
async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(headers(user).Authorization.slice(7));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await page.goto("/tasks");
}
async function seed(request: APIRequestContext, user: string) {
  const response = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/history", { headers: headers(user) });
  expect(response.ok()).toBe(true);
}
const errors = new Map<Page, string[]>();
test.beforeEach(({ page }) => { errors.set(page, []); page.on("pageerror", (error) => errors.get(page)!.push(error.message)); });
test.afterEach(({ page }) => { expect(errors.get(page) ?? []).toEqual([]); errors.delete(page); });

test("real task query combines filters, restores pagination and opens the server session", async ({ page, request }, info) => {
  const user = "b2-task-browser";
  await seed(request, user);
  await login(page, user);
  await expect(page.locator(".task-list-row")).toHaveCount(20);
  await page.getByLabel("搜索任务", { exact: true }).fill("p41-");
  await page.getByLabel("任务状态", { exact: true }).selectOption("completed");
  await page.getByLabel("工作流", { exact: true }).selectOption("devpilot-analysis");
  await page.getByLabel("创建时间起点").fill("1970-01-01T08:16:40");
  await page.getByLabel("创建时间终点").fill("1970-01-01T08:17:23");
  await page.getByRole("button", { name: "应用筛选", exact: true }).click();
  await expect(page.getByText("第 1 页 · 共 43 条", { exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.get("started_from")).toBe("1000");
  expect(new URL(page.url()).searchParams.get("started_before")).toBe("1043");
  const firstPageIds = await page.locator(".task-list-row code").allTextContents();
  await page.getByRole("button", { name: "下一页", exact: true }).click();
  await expect(page.getByText("第 2 页 · 共 43 条", { exact: true })).toBeVisible();
  const selected = await page.locator(".task-list-row code").first().innerText();
  expect(firstPageIds).not.toContain(selected);
  await page.locator(".task-list-row").first().click();
  const detail = page.getByRole("region", { name: "任务详情", exact: true });
  await expect(detail.getByText(`TASK ${selected}`, { exact: true })).toBeVisible();
  const restoredUrl = page.url();
  await page.goBack();
  await expect(detail).toHaveCount(0);
  await page.goForward();
  await expect(detail.getByText(`TASK ${selected}`, { exact: true })).toBeVisible();
  await page.reload();
  await expect(page).toHaveURL(restoredUrl);
  await expect(page.locator(".task-list-row[aria-pressed=true] code")).toHaveText(selected);
  await expect(detail.getByRole("link", { name: "在工作台查看会话" })).toBeVisible();
  await page.screenshot({ path: info.outputPath("tasks-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  await detail.scrollIntoViewIfNeeded();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("tasks-mobile.png") });
  const backend = await request.get(`http://127.0.0.1:7791/devpilot/tasks/${selected}?project_id=default`, { headers: headers(user) });
  expect(backend.ok()).toBe(true);
  const task = await backend.json();
  await detail.getByRole("link", { name: "在工作台查看会话" }).click();
  await expect(page.getByTestId("active-task-id")).toHaveText(selected);
  expect(new URL(page.url()).searchParams.get("session")).toBe(task.session_id);
});

test("project switching clears selection and a denied next page clears private task data", async ({ page, request }) => {
  const user = "b2-task-denied";
  await seed(request, user);
  await login(page, user);
  await page.locator(".task-list-row").first().click();
  await expect(page.getByRole("region", { name: "任务详情", exact: true })).toBeVisible();
  await page.getByRole("main").getByLabel("授权项目", { exact: true }).selectOption("other");
  await expect(page.getByText("本页没有任务，共 0 条", { exact: true })).toBeVisible();
  expect(new URL(page.url()).searchParams.has("task")).toBe(false);
  await expect(page.getByRole("region", { name: "任务详情", exact: true })).toHaveCount(0);
  await page.getByRole("complementary", { name: "应用侧边栏" }).getByLabel("授权项目", { exact: true }).selectOption("default");
  await expect(page.locator(".task-list-row")).toHaveCount(20);
  const revoked = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/drop-role", { headers: headers(user) });
  expect(revoked.ok()).toBe(true);
  await page.getByRole("button", { name: "下一页", exact: true }).click();
  await expect(page.getByRole("button", { name: "重新检查权限", exact: true })).toBeVisible();
  await expect(page.locator(".task-list-row")).toHaveCount(0);
  await expect(page.getByRole("region", { name: "任务详情", exact: true })).toHaveCount(0);
});
