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
  const snapshot = await request.get("http://127.0.0.1:7791/devpilot/dashboard?project_id=default", { headers: headers(user) });
  expect((await snapshot.json()).task_counts.total).toBe(43);
  const real = await request.get("http://127.0.0.1:7791/devpilot/tasks?project_id=default&limit=1", { headers: headers(user) });
  expect((await real.json()).total).toBe(Number(await page.getByTestId("dashboard-total").innerText()));
  await expect(page.locator(".insight-task")).toHaveCount(8);
  await page.screenshot({ path: info.outputPath("dashboard-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("dashboard-mobile.png") });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.getByLabel("授权项目", { exact: true }).selectOption("other");
  await expect(page.getByTestId("dashboard-total")).toHaveText("0");
  await expect(page).toHaveURL(/project=other/);
  await page.getByLabel("授权项目", { exact: true }).selectOption("default");
  await expect(page.getByTestId("dashboard-total")).toHaveText("43");
  await page.locator(".insight-task").first().getByRole("link", { name: "查看轨迹", exact: true }).click();
  await expect(page.getByTestId("summary-tasks")).toHaveText("43");
  const aggregate = await (await request.get("http://127.0.0.1:7791/devpilot/observability/summary?project_id=default", { headers: headers(user) })).json();
  expect(aggregate.coverage.task_count).toBe(43);
  await expect(page.getByTestId("summary-tokens")).toHaveText("未采集");
  await page.getByLabel("趋势指标").selectOption("tokens");
  await page.getByText("查看趋势明细", { exact: true }).click();
  await expect(page.getByRole("table").last().locator("tbody tr")).toHaveCount(aggregate.trend.buckets.length);
  for (const width of [1440, 768, 320]) {
    await page.setViewportSize({ width, height: 1000 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.getByRole("region", { name: "跨任务观测汇总", exact: true }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: info.outputPath("aggregate-mobile.png") });
  await expect(page.getByTestId("trace-tokens")).toHaveText("未采集");
  await expect(page.getByTestId("active-task-id")).not.toHaveText("尚未提交");
  await page.getByLabel("观测工作流").fill("all");
  await page.getByRole("button", { name: "应用筛选", exact: true }).click();
  await expect(page.getByTestId("summary-tasks")).toHaveText("0");
  await expect(page.getByText("所选范围没有任务，暂无趋势")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("观测工作流")).toHaveValue("all");
  await expect(page.getByTestId("summary-tasks")).toHaveText("0");
  await page.getByLabel("观测时间范围").selectOption("custom");
  const local = (seconds: number) => page.evaluate((value) => { const date = new Date(value * 1000); return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19); }, seconds);
  await page.getByLabel("观测开始时间").fill(await local(1000));
  await page.getByLabel("观测结束时间").fill(await local(1002));
  await page.getByLabel("观测工作流").fill("devpilot-analysis");
  await page.getByRole("button", { name: "应用筛选", exact: true }).click();
  await expect(page.getByTestId("summary-tasks")).toHaveText("2");
  await expect(page).toHaveURL(/started_before=1002/);
  await page.reload();
  await expect(page.getByTestId("summary-tasks")).toHaveText("2");
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: info.outputPath("aggregate-desktop.png") });
});

test("aggregate null permissions remain distinct from zero for approver and viewer", async ({ page }) => {
  const reads: string[] = [];
  page.on("request", (request) => { if (request.url().includes("/api/proxy/")) reads.push(request.url()); });
  await login(page, "b2-proposal-bob");
  await expect(page.getByTestId("dashboard-pending")).toHaveText("0");
  await expect(page.getByTestId("dashboard-total")).toHaveText("无读取权限");
  expect(reads.some((url) => url.includes("/devpilot/tasks?"))).toBe(false);
  await page.goto("/observability?project=governance");
  await expect(page.getByText("当前角色没有私有任务轨迹读取权限。", { exact: false })).toBeVisible();
  await expect(page.getByTestId("aggregate-metrics")).toHaveCount(0);
  expect(reads.some((url) => url.includes("/observability/summary?"))).toBe(false);
  await login(page, "b2-mcp-viewer");
  await expect(page.getByTestId("dashboard-total")).toHaveText("0");
  await expect(page.getByTestId("dashboard-pending")).toHaveText("无读取权限");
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
  await expect(page.getByTestId("aggregate-metrics")).toHaveCount(0);
});
