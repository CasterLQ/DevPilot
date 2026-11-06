import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const errors = new Map<Page, string[]>();
test.beforeEach(({ page }) => { errors.set(page, []); page.on("pageerror", (error) => errors.get(page)!.push(error.message)); });
test.afterEach(({ page }) => { expect(errors.get(page) ?? []).toEqual([]); errors.delete(page); });
function token(user = "b2-mcp-alice") {
  return (JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8")) as Record<string, string>)[user];
}
async function login(page: Page, user = "b2-mcp-alice") {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(token(user));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await page.goto("/mcp");
  await expect(page.getByText("Project read-only MCP")).toBeVisible();
}
const backend = "http://127.0.0.1:7791";

test("real stdio discovery/check persist and stay scoped to the current user and project", async ({ page }, testInfo) => {
  const discoveries: string[] = [];
  page.on("request", (request) => { if (/\/mcp\/servers\/project-readonly\/(tools|check)/.test(request.url())) discoveries.push(request.method()); });
  await login(page);
  expect(discoveries).toHaveLength(0);
  await page.getByRole("button", { name: "发现工具" }).click();
  await expect(page.locator(".mcp-tool-card")).toHaveCount(6);
  await expect(page.getByText("仓库未配置", { exact: true })).toHaveCount(2);
  await page.getByText("查看参数 Schema", { exact: true }).first().click();
  await expect(page.locator(".mcp-schema").first()).toContainText('"additionalProperties": false');
  const checkedResponse = page.waitForResponse((response) => response.url().endsWith("/mcp/servers/project-readonly/check") && response.request().method() === "POST");
  await page.getByRole("button", { name: "检查连接" }).click();
  expect((await (await checkedResponse).json()).status).toBe("ok");
  await expect(page.getByRole("button", { name: "检查连接" })).toBeEnabled();
  await expect(page.getByText("协议发现通过", { exact: true })).toBeVisible();
  expect(discoveries).toEqual(["GET", "POST"]);
  await page.screenshot({ path: testInfo.outputPath("mcp-desktop.png"), fullPage: true });
  await page.reload();
  await expect(page.getByText("协议发现通过", { exact: true })).toBeVisible();
  await expect(page.locator(".mcp-tool-card")).toHaveCount(0);
  expect(discoveries).toHaveLength(2);
  await page.getByLabel("MCP 项目").selectOption("other");
  await expect(page.getByText("尚无检查记录", { exact: true })).toBeVisible();
  await page.getByLabel("MCP 项目").selectOption("default");
  await expect(page.getByText("协议发现通过", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await login(page, "b2-mcp-bob");
  await expect(page.getByText("尚无检查记录", { exact: true })).toBeVisible();
});

test("viewer discovers but check is denied by the actual BFF/backend, mobile fits the viewport", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "b2-mcp-viewer");
  await expect(page.getByRole("button", { name: "检查连接" })).toHaveCount(0);
  const denied = await page.request.post("/api/proxy/devpilot/mcp/servers/project-readonly/check", { headers: { Origin: "http://127.0.0.1:3100" }, data: { project_id: "default" } });
  expect(denied.status()).toBe(403);
  await page.getByRole("button", { name: "发现工具" }).click();
  await expect(page.locator(".mcp-tool-card")).toHaveCount(6);
  await expect(page.getByText("本页没有终态调用记录")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("mcp-mobile.png"), fullPage: true });
});

test("real workflow MCP events reach private history; synthetic terminal events exercise filtering and pages", async ({ page, request }) => {
  const headers = { Authorization: `Bearer ${token("b2-mcp-history")}` };
  const run = await request.post(`${backend}/devpilot/tasks`, { headers, data: { project_id: "default", message: "分析当前项目的代码质量风险并引用项目资料", stream: false } });
  expect(run.ok()).toBe(true);
  const task = await run.json();
  const calls = await request.get(`${backend}/devpilot/mcp/calls?project_id=default&task_id=${task.task_id}`, { headers });
  expect(calls.ok()).toBe(true);
  const workflowCalls = await calls.json();
  expect(workflowCalls.total).toBeGreaterThan(0);
  expect(workflowCalls.items.every((call: { attribution: string }) => call.attribution === "recorded_mcp")).toBe(true);
  await login(page, "b2-mcp-history");
  await expect(page.getByRole("link", { name: task.task_id, exact: true }).first()).toBeVisible();
  const fixture = await request.post(`${backend}/devpilot/mcp-fixtures/history`, { headers });
  expect(fixture.ok()).toBe(true);
  const { task_id: fixtureTask } = await fixture.json();
  await page.getByRole("button", { name: "刷新数据" }).click();
  await expect(page.getByText("来源推断", { exact: true }).first()).toBeVisible();
  await page.getByLabel("按任务 ID 筛选").fill(fixtureTask);
  await page.getByRole("button", { name: "应用筛选" }).click();
  await expect(page.getByText("共 23 条终态调用", { exact: true })).toBeVisible();
  await expect(page.locator(".mcp-calls-table tbody tr")).toHaveCount(20);
  await page.getByRole("button", { name: "下一页" }).click();
  await expect(page.locator(".mcp-calls-table tbody tr")).toHaveCount(3);
  await page.getByLabel("按工具筛选").selectOption("read_project_file");
  await page.getByRole("button", { name: "应用筛选" }).click();
  await expect(page.getByText("共 12 条终态调用", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "上一页" })).toBeDisabled();
  const other = await request.get(`${backend}/devpilot/mcp/calls?project_id=default&task_id=${fixtureTask}`, { headers: { Authorization: `Bearer ${token("b2-mcp-bob")}` } });
  expect((await other.json()).total).toBe(0);
  await page.getByRole("link", { name: fixtureTask, exact: true }).first().click();
  await expect(page).toHaveURL(new RegExp(`task=${fixtureTask}`));
  await expect(page.getByTestId("active-task-id")).toHaveText(fixtureTask);
});

test("backend timeout and discovery exceptions remain safe; later role revocation clears data", async ({ page, request }) => {
  const headers = { Authorization: `Bearer ${token("b2-mcp-failure")}` };
  async function mode(value: string) {
    const result = await request.post(`${backend}/devpilot/mcp-fixtures/mode?mode=${value}`, { headers });
    expect(result.ok()).toBe(true);
  }
  try {
    await login(page, "b2-mcp-failure");
    await mode("timeout");
    await page.getByRole("button", { name: "检查连接" }).click();
    await expect(page.getByText("连接超时", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "检查连接" })).toBeEnabled();
    await mode("error");
    await page.getByRole("button", { name: "发现工具" }).click();
    await expect(page.getByText("连接不可用", { exact: true })).toBeVisible();
    await expect(page.getByText("discovery_failed", { exact: true })).toBeVisible();
    await mode("normal");
    await page.getByRole("button", { name: "发现工具" }).click();
    await expect(page.locator(".mcp-tool-card")).toHaveCount(6);
    await request.post(`${backend}/devpilot/b2-fixtures/drop-role`, { headers });
    await page.getByRole("button", { name: "刷新数据" }).click();
    await expect(page.locator(".mcp-tool-card")).toHaveCount(0);
    await expect(page.getByText("Project read-only MCP", { exact: true })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "发现工具" })).toHaveCount(0);
  } finally { await mode("normal"); }
});
