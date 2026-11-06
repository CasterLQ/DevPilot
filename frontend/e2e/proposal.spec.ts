import { test, expect, type APIRequestContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

const errors = new Map<Page, string[]>();
test.beforeEach(({ page }) => { errors.set(page, []); page.on("pageerror", (error) => errors.get(page)!.push(error.message)); });
test.afterEach(({ page }) => { expect(errors.get(page) ?? []).toEqual([]); errors.delete(page); });
function token(user = "b2-proposal-alice") {
  return (JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8")) as Record<string, string>)[user];
}
async function login(page: Page, user = "b2-proposal-alice") {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(token(user));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
}
async function seed(request: APIRequestContext) {
  const response = await request.post("http://127.0.0.1:7791/devpilot/proposal-fixtures/source", { headers: { Authorization: `Bearer ${token()}` } });
  expect(response.ok()).toBe(true);
  return (await response.json()).task_id as string;
}
async function openSource(page: Page, taskId: string) {
  await page.goto(`/workspace?project=governance&task=${taskId}`);
  await page.getByRole("button", { name: "创建治理提案" }).click();
  await expect(page.getByRole("dialog", { name: "治理提案" })).toBeVisible();
}
async function ownedActions(request: APIRequestContext, sourceId: string) {
  const response = await request.get("http://127.0.0.1:7791/devpilot/approvals?project_id=governance&limit=100", { headers: { Authorization: `Bearer ${token()}` } });
  expect(response.ok()).toBe(true);
  const page = await response.json();
  return page.approvals.filter((item: { source_task_id: string }) => item.source_task_id === sourceId);
}

test("real proposal creation freezes payload, refresh and relogin recover without another POST", async ({ page, request }, testInfo) => {
  const source = await seed(request);
  let posts = 0;
  page.on("request", (req) => { if (req.method() === "POST" && new URL(req.url()).pathname === "/api/proxy/devpilot/actions") posts++; });
  await login(page); await openSource(page, source);
  expect(posts).toBe(0);
  const created = page.waitForResponse((res) => res.request().method() === "POST" && new URL(res.url()).pathname === "/api/proxy/devpilot/actions");
  await page.getByRole("button", { name: "确认创建提案" }).click();
  const response = await created;
  expect(response.status()).toBe(202);
  const preview = await response.json();
  const dialog = page.getByRole("dialog", { name: "治理提案" });
  await expect(dialog.getByText("等待审批", { exact: true })).toBeVisible();
  expect(await dialog.getByLabel("提案完整正文").textContent()).toBe(preview.payload.body);
  await expect(dialog.getByText(preview.content_hash, { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("proposal-desktop.png") });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "创建治理提案" })).toBeFocused();
  await page.reload();
  await page.getByRole("button", { name: "创建治理提案" }).click();
  await expect(dialog.getByText(preview.action_id, { exact: true })).toBeVisible();
  expect(posts).toBe(1);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await login(page); await openSource(page, source);
  await expect(dialog.getByText(preview.action_id, { exact: true })).toBeVisible();
  expect(posts).toBe(1);
  expect(await ownedActions(request, source)).toHaveLength(1);
  const privateTask = await request.get(`http://127.0.0.1:7791/devpilot/tasks/${source}?project_id=governance`, { headers: { Authorization: `Bearer ${token("b2-proposal-bob")}` } });
  expect([403, 404]).toContain(privateTask.status());
  await dialog.getByRole("link", { name: "查看治理任务" }).click();
  await expect(page.getByTestId("active-task-id")).toHaveText(preview.task_id);
});

test("a committed proposal with a lost response retries with the same key and action", async ({ page, request }) => {
  const source = await seed(request);
  const keys: string[] = [];
  let createdAction = "";
  await page.route("**/api/proxy/devpilot/actions", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) {
      const result = await route.fetch();
      expect(result.status()).toBe(202);
      createdAction = (await result.json()).action_id;
      await route.abort("connectionreset");
    } else await route.continue();
  });
  await login(page); await openSource(page, source);
  await page.getByRole("button", { name: "确认创建提案" }).click();
  await expect(page.getByRole("button", { name: "沿用原意图重试" })).toBeVisible();
  expect(keys).toHaveLength(1);
  await page.getByRole("button", { name: "沿用原意图重试" }).click();
  await expect(page.getByRole("dialog").getByText(createdAction, { exact: true })).toBeVisible();
  expect(keys).toHaveLength(2); expect(keys[0]).toBe(keys[1]);
  expect(await ownedActions(request, source)).toHaveLength(1);
});

test("refresh restores an unsent intent without an automatic creation", async ({ page, request }) => {
  const source = await seed(request);
  const keys: string[] = [];
  await page.route("**/api/proxy/devpilot/actions", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    if (keys.length === 1) await route.abort("internetdisconnected"); else await route.continue();
  });
  await login(page); await openSource(page, source);
  await page.getByRole("button", { name: "确认创建提案" }).click();
  await expect(page.getByRole("button", { name: "沿用原意图重试" })).toBeVisible();
  expect(await ownedActions(request, source)).toHaveLength(0);
  await page.reload(); await page.getByRole("button", { name: "创建治理提案" }).click();
  await expect(page.getByRole("button", { name: "沿用原意图重试" })).toBeVisible();
  expect(keys).toHaveLength(1);
  await page.getByRole("button", { name: "沿用原意图重试" }).click();
  await expect(page.getByRole("dialog").getByText("等待审批", { exact: true })).toBeVisible();
  expect(keys[0]).toBe(keys[1]);
  expect(await ownedActions(request, source)).toHaveLength(1);
});

test("mobile preview keeps full payload and discloses disabled storage recovery", async ({ page, request }, testInfo) => {
  const source = await seed(request);
  await page.addInitScript(() => {
    const original = Storage.prototype.setItem;
    Storage.prototype.setItem = function (key: string, value: string) {
      if (key.startsWith("devpilot:proposal-intent:")) throw new DOMException("Storage disabled", "SecurityError");
      original.call(this, key, value);
    };
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page); await openSource(page, source);
  await page.getByRole("button", { name: "确认创建提案" }).click();
  await expect(page.getByText(/浏览器存储不可用/)).toBeVisible();
  await expect(page.getByRole("dialog").getByText("等待审批", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  const bounds = await page.getByRole("dialog").boundingBox();
  expect(bounds!.y).toBeGreaterThanOrEqual(0);
  expect(bounds!.y + bounds!.height).toBeLessThanOrEqual(844);
  await page.screenshot({ path: testInfo.outputPath("proposal-mobile.png") });
  await page.getByRole("button", { name: "关闭提案" }).click();
  await page.reload(); await page.getByRole("button", { name: "创建治理提案" }).click();
  await expect(page.getByRole("dialog").getByText("等待审批", { exact: true })).toBeVisible();
  expect(await ownedActions(request, source)).toHaveLength(1);
});

test("proposal access denial clears the source workspace; restored viewer access can read the source", async ({ page, request }) => {
  const source = await seed(request);
  const headers = { Authorization: `Bearer ${token()}` };
  async function setRole(role: string) {
    const response = await request.post(`http://127.0.0.1:7791/devpilot/proposal-fixtures/role?role=${role}`, { headers });
    expect(response.ok()).toBe(true);
  }
  await login(page);
  await page.goto(`/workspace?project=governance&task=${source}`);
  await page.getByRole("button", { name: "创建治理提案" }).click();
  await expect(page.getByRole("button", { name: "确认创建提案" })).toBeVisible();
  await page.keyboard.press("Escape");
  try {
    await setRole("none");
    const refused = page.waitForResponse((response) => response.url().includes("/api/proxy/devpilot/approvals?"));
    await page.getByRole("button", { name: "创建治理提案" }).click();
    expect((await refused).status()).toBe(404);
    await expect(page.getByRole("button", { name: "创建治理提案" })).toHaveCount(0);
    await expect(page.getByRole("heading", { name: "Synthetic governance report", exact: true })).toHaveCount(0);
    await expect(page.getByTestId("active-task-id").filter({ hasText: source })).toHaveCount(0);
    await setRole("viewer");
    await page.reload();
    await expect(page.getByRole("heading", { name: "Synthetic governance report", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "创建治理提案" })).toHaveCount(0);
  } finally { await setRole("developer"); }
});
