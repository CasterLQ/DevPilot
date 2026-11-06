import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

function headers(user: string) {
  const credentials = JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8"));
  return { Authorization: `Bearer ${credentials[user]}` };
}
async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(headers(user).Authorization.slice(7));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
}
const errors = new Map<Page, string[]>();
test.beforeEach(({ page }) => { errors.set(page, []); page.on("pageerror", (error) => errors.get(page)!.push(error.message)); });
test.afterEach(({ page }) => { expect(errors.get(page) ?? []).toEqual([]); errors.delete(page); });

test("dashboard counts match real authorized task totals and link to the selected trace", async ({ page, request }, info) => {
  const user = "analytics-alice";
  const fixture = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/history", { headers: headers(user) });
  expect(fixture.ok()).toBe(true);
  await login(page, user);
  await page.getByLabel("总览时间范围").selectOption("0");
  await expect(page.getByTestId("dashboard-total")).toHaveText("43");
  await expect(page.getByTestId("dashboard-completed")).toHaveText("43");
  const real = await request.get("http://127.0.0.1:7791/devpilot/tasks?project_id=default&limit=1", { headers: headers(user) });
  expect((await real.json()).total).toBe(Number(await page.getByTestId("dashboard-total").innerText()));
  await expect(page.locator(".insight-task")).toHaveCount(8);
  await page.screenshot({ path: info.outputPath("dashboard-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("dashboard-mobile.png") });
  await page.locator(".insight-task").first().getByRole("link", { name: "查看轨迹", exact: true }).click();
  await expect(page.getByTestId("trace-tokens")).toHaveText("未采集");
  await expect(page.getByTestId("active-task-id")).not.toHaveText("尚未提交");
});

test("persisted tool events refresh and project or permission changes clear the trace", async ({ page, request }, info) => {
  const user = "analytics-denied";
  const started = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/task?manual=true", { headers: headers(user) });
  expect(started.ok()).toBe(true);
  const { task_id: taskId } = await started.json();
  await login(page, user);
  await page.goto(`/observability?project=default&task=${taskId}`);
  await expect(page.getByTestId("active-task-id")).toHaveText(taskId);
  await expect(page.getByTestId("trace-tokens")).toHaveText("未采集");
  await request.post(`http://127.0.0.1:7791/devpilot/b2-fixtures/finish/${taskId}`, { headers: headers(user) });
  await expect(page.getByTestId("trace-tools-succeeded")).toHaveText("1");
  await page.getByRole("tab", { name: "Sources", exact: true }).click();
  await expect(page.getByText("fixture:read-only", { exact: true })).toBeVisible();
  await page.screenshot({ path: info.outputPath("trace-desktop.png") });
  for (const width of [768, 320]) {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.getByRole("region", { name: "任务执行观测" }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("trace-mobile.png") });
  await page.getByLabel("观测项目").selectOption("other");
  await expect(page.getByTestId("active-task-id")).toHaveCount(0);
  await expect(page.getByText("本页没有任务，共 0 条", { exact: true })).toBeVisible();
  await page.getByLabel("观测项目").selectOption("default");
  await page.getByLabel("任务 ID", { exact: true }).fill(taskId);
  await page.getByRole("button", { name: "打开轨迹", exact: true }).click();
  await expect(page.getByTestId("active-task-id")).toHaveText(taskId);
  await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/drop-role", { headers: headers(user) });
  await page.getByRole("button", { name: "刷新轨迹", exact: true }).click();
  await expect(page.getByRole("button", { name: "重新检查权限", exact: true })).toBeVisible();
  await expect(page.getByTestId("active-task-id")).toHaveCount(0);
});
