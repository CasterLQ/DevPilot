import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

function headers(user: string) {
  const credentials = JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8"));
  return { Authorization: `Bearer ${credentials[user]}` };
}
async function login(page: Page, user: string, route: string) {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(headers(user).Authorization.slice(7));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await page.goto(route);
}
async function logout(page: Page) { await page.getByRole("button", { name: "退出登录", exact: true }).click(); }
const errors = new Map<Page, string[]>();
test.beforeEach(({ page }) => { errors.set(page, []); page.on("pageerror", (error) => errors.get(page)!.push(error.message)); });
test.afterEach(({ page }) => { expect(errors.get(page) ?? []).toEqual([]); errors.delete(page); });

test("memory capture, confirmed edit, relogin persistence, search and deletion use the backend", async ({ page }, info) => {
  await login(page, "resource-alice", "/memory");
  await page.getByLabel("要保存的记忆").fill("报告使用 JSON，项目使用 FastAPI");
  await page.getByRole("button", { name: "保存记忆", exact: true }).click();
  await expect(page.getByText("本次已保存 2 条记忆", { exact: false })).toBeVisible();
  const record = page.getByRole("article", { name: "记忆 output_format", exact: true });
  await record.getByRole("button", { name: "编辑", exact: true }).click();
  await page.getByLabel("新的记忆内容").fill("Markdown");
  await page.getByRole("button", { name: "确认保存", exact: true }).click();
  await expect(record).toContainText("Markdown");
  await logout(page); await login(page, "resource-alice", "/memory");
  await expect(record).toContainText("Markdown");
  await record.getByText("来源和修订信息", { exact: true }).click();
  await expect(record).toContainText("v2");
  await page.screenshot({ path: info.outputPath("memory-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("memory-mobile.png") });
  await page.getByLabel("搜索记忆", { exact: true }).fill("Markdown");
  await page.getByRole("button", { name: "搜索", exact: true }).click();
  await expect(page.getByRole("article")).toHaveCount(1);
  await record.getByRole("button", { name: "删除", exact: true }).click();
  await page.getByRole("button", { name: "确认删除", exact: true }).click();
  await expect(page.getByText("本页没有记忆，共 0 条", { exact: true })).toBeVisible();
  await page.getByLabel("要保存的记忆").fill("我的 API Key 是 sk-synthetic-secret-value");
  await page.getByRole("button", { name: "保存记忆", exact: true }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("输入未被接受");
});

test("memory project scope, another user, viewer and revocation hide private records", async ({ page, request }) => {
  const captured = await request.post("http://127.0.0.1:7791/devpilot/memories", { headers: headers("resource-denied"), data: { project_id: "default", message: "报告使用 JSON，项目使用 FastAPI" } });
  expect(captured.ok()).toBe(true);
  await login(page, "resource-denied", "/memory");
  await expect(page.getByRole("article")).toHaveCount(2);
  await page.getByLabel("记忆项目").selectOption("other");
  await expect(page.getByRole("article")).toHaveCount(1);
  await expect(page.getByRole("article")).toContainText("user_preference");
  await page.getByLabel("记忆项目").selectOption("default");
  await expect(page.getByRole("article")).toHaveCount(2);
  const revoked = await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/drop-role", { headers: headers("resource-denied") });
  expect(revoked.ok()).toBe(true);
  await page.getByRole("button", { name: "刷新记忆", exact: true }).click();
  await expect(page.getByRole("button", { name: "重新检查权限", exact: true })).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(0);
  await logout(page); await login(page, "resource-viewer", "/memory");
  await expect(page.getByRole("button", { name: "保存记忆", exact: true })).toHaveCount(0);
  await expect(page.getByText("本页没有记忆，共 0 条", { exact: true })).toBeVisible();
});

test("knowledge upload, actual indexing, evidence retrieval and deletion persist", async ({ page }, info) => {
  await login(page, "resource-alice", "/knowledge");
  await page.getByLabel("上传项目文档", { exact: true }).setInputFiles({ name: "resource-guide.md", mimeType: "text/markdown", buffer: Buffer.from("# QUARTZ project\nQUARTZ 项目的请求超时重试最多三次，使用指数退避。", "utf8") });
  await page.getByRole("button", { name: "上传文档", exact: true }).click();
  const documentRow = page.getByRole("article", { name: "文档 resource-guide.md", exact: true });
  await expect(documentRow).toContainText("unindexed");
  await page.getByRole("button", { name: "重建项目索引", exact: true }).click();
  await page.getByRole("button", { name: "确认重建", exact: true }).click();
  await expect(page.getByTestId("knowledge-index-state")).toHaveText("ready", { timeout: 30_000 });
  await expect(documentRow).toContainText("indexed");
  await page.getByLabel("检索问题", { exact: true }).fill("QUARTZ 项目的重试次数");
  await page.getByRole("button", { name: "检索测试", exact: true }).click();
  await expect(page.locator(".knowledge-result").filter({ hasText: "resource-guide.md" })).toContainText("knowledge:default:resource-guide.md:");
  await page.reload();
  await expect(documentRow).toContainText("indexed");
  await page.screenshot({ path: info.outputPath("knowledge-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("knowledge-mobile.png") });
  await documentRow.getByRole("button", { name: "删除文档", exact: true }).click();
  await page.getByRole("button", { name: "确认删除文档", exact: true }).click();
  await expect(documentRow).toHaveCount(0);
  await page.getByLabel("检索问题", { exact: true }).fill("QUARTZ 项目的重试次数");
  await page.getByRole("button", { name: "检索测试", exact: true }).click();
  await expect(page.getByText(/本次返回/)).toBeVisible();
  await expect(page.locator(".knowledge-result").filter({ hasText: "resource-guide.md" })).toHaveCount(0);
});

test("knowledge is project-shared for viewers and clears on project switch or revoked access", async ({ page, request }) => {
  const response = await request.post("http://127.0.0.1:7791/devpilot/knowledge/documents", { headers: headers("resource-bob"), data: { project_id: "default", filename: "shared-brief.txt", content: "Shared project resource document." } });
  expect(response.status()).toBe(201);
  await login(page, "resource-viewer", "/knowledge");
  await expect(page.getByRole("article", { name: "文档 shared-brief.txt", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "上传文档", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "删除文档", exact: true })).toHaveCount(0);
  await page.getByLabel("知识项目").selectOption("other");
  await expect(page.getByRole("article")).toHaveCount(0);
  const denied = await request.post("http://127.0.0.1:7791/devpilot/knowledge/documents", { headers: headers("resource-viewer"), data: { project_id: "default", filename: "forbidden.txt", content: "Forbidden" } });
  expect([403, 404]).toContain(denied.status());
  await logout(page); await login(page, "resource-bob", "/knowledge");
  await expect(page.getByRole("article", { name: "文档 shared-brief.txt", exact: true })).toBeVisible();
  await request.post("http://127.0.0.1:7791/devpilot/b2-fixtures/drop-role", { headers: headers("resource-bob") });
  await page.getByRole("button", { name: "刷新知识状态", exact: true }).click();
  await expect(page.getByRole("button", { name: "重新检查权限", exact: true })).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(0);
});
