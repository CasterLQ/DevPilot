import { test, expect, type APIRequestContext, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

function headers(user = "b2-proposal-alice") {
  const credentials = JSON.parse(readFileSync(path.join(process.env.DEVPILOT_E2E_STATE!, "credentials.json"), "utf8"));
  return { Authorization: `Bearer ${credentials[user]}` };
}
async function login(page: Page, reviewer = false) {
  await page.goto("/login");
  await page.getByLabel("访问令牌").fill(headers(reviewer ? "b2-proposal-bob" : undefined).Authorization.slice(7));
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
  await page.goto("/approvals");
}
async function create(request: APIRequestContext, mode = "success") {
  const source = await request.post("http://127.0.0.1:7791/devpilot/proposal-fixtures/source", { headers: headers() });
  expect(source.ok()).toBe(true);
  const response = await request.post("http://127.0.0.1:7791/devpilot/actions", {
    headers: { ...headers(), "Idempotency-Key": `governance-${crypto.randomUUID()}` },
    data: { source_task_id: (await source.json()).task_id },
  });
  expect(response.status()).toBe(202);
  const preview = await response.json();
  const configured = await request.post(`http://127.0.0.1:7791/devpilot/governance-fixtures/${preview.task_id}?mode=${mode}`, { headers: headers() });
  expect(configured.ok()).toBe(true);
  return preview;
}
async function stats(request: APIRequestContext, taskId: string) {
  const result = await request.get(`http://127.0.0.1:7791/devpilot/governance-fixtures/${taskId}`, { headers: headers() });
  expect(result.ok()).toBe(true);
  return result.json();
}
async function approve(page: Page) {
  await login(page, true);
  await expect(page.getByRole("button", { name: "批准", exact: true })).toBeEnabled();
  await page.getByRole("button", { name: "批准", exact: true }).click();
  await expect(page.getByText("审批已批准", { exact: true })).toBeVisible();
}
const errors = new Map<Page, string[]>();
test.beforeEach(({ page }) => { errors.set(page, []); page.on("pageerror", (error) => errors.get(page)!.push(error.message)); });
test.afterEach(({ page }) => { expect(errors.get(page) ?? []).toEqual([]); errors.delete(page); });

test("approve, requester resume and repeat resume produce exactly one fixture Issue", async ({ page, request }, testInfo) => {
  const preview = await create(request);
  const privateRequests: string[] = [];
  page.on("request", (req) => { if (req.url().includes(`/devpilot/tasks/${preview.task_id}`)) privateRequests.push(req.url()); });
  await approve(page);
  expect(privateRequests).toEqual([]);
  for (const suffix of ["", "/events"]) {
    const denied = await request.get(`http://127.0.0.1:7791/devpilot/tasks/${preview.task_id}${suffix}?project_id=governance`, { headers: headers("b2-proposal-bob") });
    expect([403, 404]).toContain(denied.status());
  }
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await login(page);
  await page.getByRole("button", { name: "恢复执行", exact: true }).click();
  await expect(page.getByTestId("governance-business-status")).toHaveText("已完成");
  await expect(page.getByRole("region", { name: "治理任务执行详情" }).getByRole("link", { name: /查看 Issue/ })).toHaveAttribute("href", /^https:\/\/github.com\/test-org\/demo\/issues\/\d+$/);
  const repeated = await request.post(`http://127.0.0.1:7791/devpilot/tasks/${preview.task_id}/resume`, { headers: headers() });
  expect(repeated.ok()).toBe(true);
  expect((await stats(request, preview.task_id)).posts).toBe(1);
  await page.screenshot({ path: testInfo.outputPath("approval-result-desktop.png") });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("region", { name: "治理任务执行详情" }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath("approval-result-mobile.png") });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("reject and revoke preserve zero sends and expose their guard states", async ({ page, request }) => {
  const rejected = await create(request);
  await login(page, true);
  await page.getByRole("button", { name: "拒绝", exact: true }).click();
  await expect(page.getByText("审批已拒绝", { exact: true })).toBeVisible();
  const result = await request.post(`http://127.0.0.1:7791/devpilot/tasks/${rejected.task_id}/resume`, { headers: headers() });
  expect(result.status()).toBe(200);
  expect(await result.json()).toMatchObject({ outcome: "failed", reason_code: "approval_rejected" });
  expect((await stats(request, rejected.task_id)).posts).toBe(0);
  const revoked = await create(request);
  await page.reload();
  await page.getByRole("button", { name: "撤销审批", exact: true }).click();
  await expect(page.getByText("审批已撤销", { exact: true })).toBeVisible();
  expect((await stats(request, revoked.task_id)).posts).toBe(0);
});

test("requester cancels through the real cancellation envelope without dispatch", async ({ page, request }) => {
  const preview = await create(request);
  await login(page);
  await page.getByRole("button", { name: "取消任务", exact: true }).click();
  await expect(page.getByTestId("governance-business-status")).toHaveText("已取消");
  expect((await stats(request, preview.task_id)).posts).toBe(0);
  await expect(page.getByRole("button", { name: "恢复执行", exact: true })).toHaveCount(0);
});

test("uncertain send is reconciled from approver preview without another send or private GET", async ({ page, request }) => {
  const preview = await create(request, "unknown");
  await approve(page);
  const result = await request.post(`http://127.0.0.1:7791/devpilot/tasks/${preview.task_id}/resume`, { headers: headers() });
  expect(await result.json()).toMatchObject({ operation_state: "unknown", lifecycle: "reconciliation_required" });
  const requests: string[] = [];
  page.on("request", (req) => { if (new URL(req.url()).pathname === `/api/proxy/devpilot/tasks/${preview.task_id}`) requests.push(req.method()); });
  await page.reload();
  await expect(page.getByRole("button", { name: "恢复执行", exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "只读核对", exact: true }).click();
  await expect(page.getByRole("link", { name: /查看 Issue/ })).toBeVisible();
  expect(requests).toEqual([]);
  expect((await stats(request, preview.task_id)).posts).toBe(1);
});

test("late cancellation retains the verified success and Issue result", async ({ page, request }) => {
  const preview = await create(request, "late_cancel");
  await approve(page);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await login(page);
  await page.getByRole("button", { name: "恢复执行", exact: true }).click();
  await expect(page.getByTestId("governance-business-status")).toHaveText("已完成");
  await expect(page.getByText(/取消请求与外部成功并存/)).toBeVisible();
  expect((await stats(request, preview.task_id)).posts).toBe(1);
});
