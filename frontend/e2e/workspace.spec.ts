import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const browserErrors = new Map<Page, string[]>();
test.beforeEach(({ page }) => {
  browserErrors.set(page, []);
  page.on("pageerror", (error) => browserErrors.get(page)!.push(error.message));
});
test.afterEach(({ page }) => { expect(browserErrors.get(page) ?? []).toEqual([]); browserErrors.delete(page); });

function token(user = "b2-alice") { return (JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8")) as Record<string, string>)[user]; }
async function login(page: Page, user = "b2-alice") {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(token(user));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await page.goto("/workspace");
  await expect(page.getByRole("heading", { name: "Agent 工作台" })).toBeVisible();
}

test("real backend: two persisted turns, refresh, history selection, third turn and relogin", async ({ page, request }) => {
  await login(page);
  const submitted: Record<string, unknown>[] = [];
  page.on("request", (request) => { if (request.method() === "POST" && request.url().endsWith("/api/proxy/devpilot/tasks")) submitted.push(request.postDataJSON()); });
  await page.getByLabel("研发任务内容").fill("记住报告使用 Markdown");
  await page.getByRole("button", { name: "提交任务" }).click();
  await expect(page.getByTestId("task-state")).toContainText("已完成");
  const firstTask = await page.getByTestId("active-task-id").innerText();
  const firstView = await (await request.get(`http://127.0.0.1:7791/devpilot/tasks/${firstTask}`, { headers: { Authorization: `Bearer ${token()}` } })).json();
  await page.getByLabel("研发任务内容").fill("记住报告使用 JSON");
  await page.getByRole("button", { name: "提交任务" }).click();
  await expect(page.getByTestId("active-task-id")).not.toHaveText(firstTask);
  await expect(page.getByTestId("task-state")).toContainText("已完成");
  expect(submitted).toHaveLength(2);
  expect(submitted[1].session_id).toBe(firstView.session_id);
  expect(submitted[0].session_id).toBeUndefined();
  const secondTask = await page.getByTestId("active-task-id").innerText();
  const url = page.url();
  expect(url).toContain(`task=${secondTask}`);
  await page.goBack();
  await expect(page.getByTestId("active-task-id")).toHaveText(firstTask);
  await page.goBack();
  await expect(page.getByTestId("active-task-id")).toHaveText("尚未提交");
  await page.goto(url);
  await page.reload();
  await expect(page.getByTestId("active-task-id")).toHaveText(secondTask);
  await expect(page.getByTestId("task-state")).toContainText("已完成");
  await expect(page.locator(".user-prompt")).toHaveText(["记住报告使用 Markdown", "记住报告使用 JSON"]);
  await expect(page).toHaveURL(new RegExp(`session=${firstView.session_id}`));
  await page.goto("/workspace?project=default");
  await page.getByRole("button", { name: new RegExp(firstTask) }).click();
  await expect(page.locator(".user-prompt")).toHaveCount(2);
  await page.goto(`/workspace?project=default&session=${firstView.session_id}`);
  await expect(page.locator(".user-prompt")).toHaveCount(2);
  await page.getByLabel("研发任务内容").fill("记住报告使用 Markdown");
  await page.getByRole("button", { name: "提交任务" }).click();
  await expect(page.getByTestId("task-state")).toContainText("已完成");
  await expect.poll(() => submitted.length).toBe(3);
  expect(submitted[2].session_id).toBe(firstView.session_id);
  const thirdTask = await page.getByTestId("active-task-id").innerText();
  await page.reload();
  await expect(page.locator(".user-prompt")).toHaveText(["记住报告使用 Markdown", "记住报告使用 JSON", "记住报告使用 Markdown"]);
  await expect(page.getByTestId("active-task-id")).toHaveText(thirdTask);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(page).toHaveURL(/login/);
  await login(page);
  await page.getByRole("button", { name: new RegExp(firstTask) }).click();
  await expect(page.locator(".user-prompt")).toHaveCount(3);
  await expect(page.getByTestId("active-task-id")).toHaveText(thirdTask);
  expect(submitted).toHaveLength(3);
  await page.screenshot({ path: "test-results/p41/history-desktop.png", fullPage: true });
});

test("Mock model with real retrieval renders Agents, Tools, Sources and Context", async ({ page }) => {
  test.setTimeout(120_000);
  await login(page);
  await page.getByLabel("研发任务内容").fill("只根据项目文档解释请求超时后的重试规范。");
  await page.getByRole("button", { name: "提交任务" }).click();
  await expect(page.getByTestId("task-state")).toContainText("已完成", { timeout: 90_000 });
  await expect(page.getByLabel("对话记录")).toContainText("三次");
  await page.getByRole("tab", { name: "Agents", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Research");
  await page.getByRole("tab", { name: "Tools", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("search_project_knowledge");
  await page.getByRole("tab", { name: "Sources", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("retry.md");
  await page.getByRole("tab", { name: "Context", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("context_prepared");
  await page.screenshot({ path: "test-results/p41/analysis.png", fullPage: true });
});

test("another user cannot restore the owner's private task", async ({ page, request }) => {
  const created = await request.post("http://127.0.0.1:7791/devpilot/tasks", { headers: { Authorization: `Bearer ${token()}` }, data: { project_id: "default", message: "记住报告使用 Markdown", stream: false } });
  expect(created.ok()).toBe(true);
  const own = await created.json();
  await login(page, "b2-bob");
  await page.goto(`/workspace?project=default&task=${own.task_id}`);
  await expect(page.getByRole("alert").filter({ hasText: "任务或资源不存在" })).toBeVisible();
  await expect(page.getByLabel("对话记录")).not.toContainText("只输出中文");
});

test("network retry follows the real persisted GET stream without creating a task", async ({ page, request }) => {
  await login(page);
  const response = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/task", { headers: { Authorization: `Bearer ${token()}` } });
  const { task_id: id } = await response.json();
  let attempts = 0;
  let posts = 0;
  page.on("request", (req) => { if (req.method() === "POST" && req.url().endsWith("/devpilot/tasks")) posts++; });
  await page.route(`**/api/proxy/devpilot/tasks/${id}/events?*`, async (route) => { attempts++; if (attempts === 1) await route.abort("internetdisconnected"); else await route.continue(); });
  await page.goto(`/workspace?project=default&task=${id}`);
  await expect(page.getByRole("status").filter({ hasText: "正在重连" })).toBeVisible();
  await expect(page.getByRole("button", { name: "恢复事件流 / 刷新状态" })).toBeVisible();
  await expect(page.getByText("tool_completed", { exact: false })).toBeVisible();
  expect(attempts).toBe(2);
  expect(posts).toBe(0);
});

test("manual disconnect stops follow and switching project removes the old task", async ({ page, request }) => {
  await login(page);
  const response = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/task?manual=true", { headers: { Authorization: `Bearer ${token()}` } });
  const { task_id: id } = await response.json();
  const following = page.waitForRequest((req) => new URL(req.url()).pathname === `/api/proxy/devpilot/tasks/${id}/events`);
  await page.goto(`/workspace?project=default&task=${id}`);
  await following;
  await expect(page).toHaveURL(/session=/);
  await expect(page.getByRole("button", { name: "中断连接" })).toBeVisible();
  await page.getByRole("button", { name: "中断连接" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "已断开浏览器事件连接" })).toBeVisible();
  await page.getByLabel("授权项目", { exact: true }).selectOption("other");
  await expect(page.getByTestId("active-task-id")).toHaveText("尚未提交");
  await expect(page).toHaveURL(/project=other$/);
  expect((await request.post(`http://127.0.0.1:7791/devpilot/b2-fixtures/finish/${id}`, { headers: { Authorization: `Bearer ${token()}` } })).ok()).toBe(true);
});

test("mobile panels and token revocation remove private state", async ({ page, request }) => {
  await login(page, "b2-expiring");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "执行轨迹", exact: true }).click();
  await expect(page.getByLabel("任务检查器")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: "test-results/p41/mobile.png", fullPage: true });
  await page.getByRole("button", { name: "对话", exact: true }).click();
  await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/revoke", { headers: { Authorization: `Bearer ${token("b2-expiring")}` } });
  await page.reload();
  await expect(page).toHaveURL(/login/);
  await expect(page.getByLabel("研发任务内容")).not.toBeVisible();
});

test("real history APIs: list search, session and turn pages, null original input", async ({ page, request }) => {
  const fixture = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/history", { headers: { Authorization: `Bearer ${token()}` } });
  expect(fixture.ok()).toBe(true);
  const { session_id, last_task_id } = await fixture.json();
  await login(page);
  const list = page.getByLabel("会话列表", { exact: true });
  await list.getByLabel("搜索历史会话").fill("fixture page");
  await list.getByRole("button", { name: "搜索", exact: true }).click();
  await expect(list.locator(".session-history-item")).toHaveCount(20);
  const firstPage = await list.locator(".session-history-item strong").allTextContents();
  await list.getByRole("button", { name: "下一页", exact: true }).click();
  await expect(list.locator(".session-history-item")).toHaveCount(1);
  expect(firstPage).not.toContain(await list.locator(".session-history-item strong").innerText());
  await list.getByRole("button", { name: "上一页", exact: true }).click();
  await expect(list.locator(".session-history-item strong")).toHaveText(firstPage);
  await list.getByLabel("搜索历史会话").fill("fixture missing %_");
  await list.getByRole("button", { name: "搜索", exact: true }).click();
  await expect(list.getByText("当前项目没有匹配的会话。")).toBeVisible();
  await expect(list.getByText("0 / 0", { exact: true })).toBeVisible();
  await list.getByLabel("搜索历史会话").fill("fixture multi-turn");
  await list.getByRole("button", { name: "搜索", exact: true }).click();
  await list.getByRole("button", { name: /fixture multi-turn/ }).click();
  await expect(page.getByTestId("active-task-id")).toHaveText(last_task_id);
  await expect(page.getByText("原始输入暂不可用", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "读取更多会话轮次" })).toBeVisible();
  await page.getByRole("button", { name: "读取更多会话轮次" }).click();
  await expect(page.locator(".user-prompt")).toHaveCount(21);
  await expect(page.locator(".message-assistant")).toHaveCount(22);
  await expect(page.getByText("原始输入暂不可用", { exact: true })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "读取更多会话轮次" })).not.toBeVisible();
  expect(await page.locator(".user-prompt").allTextContents()).toEqual(Array.from({ length: 21 }, (_, i) => `fixture history prompt ${String(i + 1).padStart(2, "0")}`));
  await expect(page.getByLabel("对话记录")).not.toContainText("fixture-only-private-context");
  const taskPage = await page.request.get("/api/proxy/devpilot/tasks?project_id=default&limit=1&offset=1&q=fixture%20multi-turn");
  expect(taskPage.status()).toBe(200);
  expect(await taskPage.json()).toMatchObject({ total: 22, limit: 1, offset: 1, items: [expect.objectContaining({ session_id })] });
  const turnPage = await page.request.get(`/api/proxy/devpilot/sessions/${session_id}?project_id=default&limit=1&offset=1`);
  expect(await turnPage.json()).toMatchObject({ total: 22, limit: 1, offset: 1, items: [{ user_message: "fixture history prompt 01" }] });
  await page.screenshot({ path: "test-results/p41/history-paging.png", fullPage: true });
});

test("history isolates users and projects, logout removes old history", async ({ page, request }) => {
  const created = await request.post("http://127.0.0.1:7791/devpilot/tasks", { headers: { Authorization: `Bearer ${token()}` }, data: { project_id: "default", message: "记住报告使用 JSON", stream: false } });
  const own = await created.json();
  await login(page);
  await page.goto(`/workspace?project=default&session=${own.session_id}&task=${own.task_id}`);
  await expect(page.locator(".user-prompt")).toHaveText(["记住报告使用 JSON"]);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await login(page, "b2-bob");
  await page.goto(`/workspace?project=default&session=${own.session_id}`);
  await expect(page.getByRole("alert").filter({ hasText: "会话详情不可用" })).toBeVisible();
  await expect(page.getByLabel("研发任务内容")).toBeDisabled();
  await expect(page.locator(".user-prompt")).toHaveCount(0);
  const foreign = await page.request.get(`/api/proxy/devpilot/sessions/${own.session_id}?project_id=default`);
  expect(foreign.status()).toBe(404);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await login(page);
  await page.goto(`/workspace?project=other&session=${own.session_id}`);
  await expect(page.getByRole("alert").filter({ hasText: "会话详情不可用" })).toBeVisible();
  await expect(page.locator(".user-prompt")).toHaveCount(0);
  const wrongProject = await page.request.get(`/api/proxy/devpilot/sessions/${own.session_id}?project_id=other`);
  expect(wrongProject.status()).toBe(404);
});

for (const entry of ["task", "list", "detail"] as const) {
test(`role revocation from ${entry} clears cached history without reposting`, async ({ page, request }) => {
  const user = `b2-role-${entry}`;
  const headers = { Authorization: `Bearer ${token(user)}` };
  const created = entry === "detail"
    ? await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/history", { headers })
    : await request.post("http://127.0.0.1:7791/devpilot/tasks", { headers, data: { project_id: "default", message: "记住报告使用 Markdown", stream: false } });
  expect(created.ok()).toBe(true);
  const data = await created.json();
  const own = { session_id: data.session_id, task_id: data.task_id ?? data.last_task_id };
  await login(page, user);
  await page.goto(`/workspace?project=default&task=${own.task_id}&session=${own.session_id}`);
  await expect(page.locator(".user-prompt").first()).toBeVisible();
  const list = page.getByLabel("会话列表", { exact: true });
  if (entry === "detail") {
    await list.getByLabel("搜索历史会话").fill("fixture multi-turn");
    await list.getByRole("button", { name: "搜索", exact: true }).click();
  }
  await expect(list.getByRole("button", { name: entry === "detail" ? /fixture multi-turn/ : new RegExp(own.task_id) })).toBeVisible();
  let posts = 0;
  page.on("request", (req) => { if (req.method() === "POST" && req.url().endsWith("/devpilot/tasks")) posts++; });
  expect((await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/drop-role", { headers })).ok()).toBe(true);
  if (entry === "task") await page.getByRole("button", { name: "恢复事件流 / 刷新状态" }).click();
  else if (entry === "detail") await page.getByRole("button", { name: "读取更多会话轮次" }).click();
  else {
    await list.getByLabel("搜索历史会话").fill("after role revocation");
    await list.getByRole("button", { name: "搜索", exact: true }).click();
  }
  const denied = await page.request.get(`/api/proxy/devpilot/sessions/${own.session_id}?project_id=default`);
  expect(denied.status()).toBe(404);
  await expect(page.locator(".user-prompt")).toHaveCount(0);
  await expect(page.getByLabel("会话列表", { exact: true }).locator(".session-history-item")).toHaveCount(0);
  await expect(page.getByLabel("研发任务内容")).toBeDisabled();
  expect(posts).toBe(0);
});
}
