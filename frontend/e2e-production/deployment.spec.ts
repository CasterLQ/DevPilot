import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

test("production HTTPS login, persisted stream, and cross-process logout revocation", async ({ page, context, request }) => {
  const credentials = JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8"));
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const login = await page.goto("/login");
  expect(login?.headers()["content-security-policy"]).toContain("'strict-dynamic'");
  expect(await page.locator("script[nonce]").count()).toBeGreaterThan(0);
  await page.getByLabel("访问令牌").fill(credentials["b2-alice"]);
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  const cookie = (await context.cookies()).find((value) => value.name === "devpilot_session")!;
  expect(cookie.secure && cookie.httpOnly && cookie.sameSite === "Strict").toBe(true);
  expect(cookie.value).toMatch(/^[a-f0-9]{64}$/);
  const replicaHeaders = { Cookie: `devpilot_session=${cookie.value}` };
  expect((await request.get("http://127.0.0.1:3091/api/session/me", { headers: replicaHeaders })).status()).toBe(200);
  await page.goto("/workspace");
  await page.getByLabel("研发任务内容").fill("记住报告使用 Markdown");
  const responsePromise = page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/api/proxy/devpilot/tasks"));
  await page.getByRole("button", { name: "提交任务" }).click();
  const streamed = await responsePromise;
  expect(streamed.headers()["content-type"]).toContain("text/event-stream");
  await expect(page.getByTestId("task-state")).toContainText("已完成", { timeout: 60_000 });
  const taskId = await page.getByTestId("active-task-id").innerText();
  const view = await request.get(`http://127.0.0.1:7791/devpilot/tasks/${taskId}`, { headers: { Authorization: `Bearer ${credentials["b2-alice"]}` } });
  expect(view.ok()).toBe(true);
  await page.reload();
  await expect(page.getByTestId("active-task-id")).toHaveText(taskId);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(page).toHaveURL(/login/);
  expect((await request.get("http://127.0.0.1:3091/api/session/me", { headers: replicaHeaders })).status()).toBe(401);
  // Web logout revokes the Web session, not the operator's backend API credential.
  expect((await request.get("http://127.0.0.1:7791/devpilot/me", { headers: { Authorization: `Bearer ${credentials["b2-alice"]}` } })).status()).toBe(200);
  expect(errors).toEqual([]);
});
