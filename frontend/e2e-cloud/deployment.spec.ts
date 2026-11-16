import { test, expect, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "../..");
const base = "https://devpilot.lqtoday.top";
// Captured in memory; never sent to reporters, screenshots, traces or CLI arguments.
const credentials = JSON.parse(execFileSync("python", [path.join(root, "artifacts/cloud-deployment/remote.py"), "--command", "cat /home/lq/apps/devpilot/shared/secrets/initial-credentials.json"], { encoding: "utf8" }));
const stateFile = path.join(root, `artifacts/cloud-deployment/${process.env.DEVPILOT_REPO_SMOKE ? "cloud-repo-smoke-state" : "cloud-smoke-state"}.json`);
const readState = () => existsSync(stateFile) ? JSON.parse(readFileSync(stateFile, "utf8")) : {};
const saveState = (value: object) => writeFileSync(stateFile, JSON.stringify(value, null, 2));

async function login(page: Page, user: string) {
  await page.goto("/login");
  await expect(page.getByLabel("访问令牌")).toBeVisible();
  await page.evaluate((value) => { (document.getElementById("access-token") as HTMLInputElement).value = value; }, credentials[user].token);
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/);
}

test("cloud HTTPS, real knowledge indexing and MCP, then one bounded real-model task", async ({ page, context }, info) => {
  const errors: string[] = []; page.on("pageerror", (error) => errors.push(error.message));
  expect((await context.request.get("/api/ready")).status()).toBe(200);
  const response = await page.goto("/login");
  expect(response?.headers()["content-security-policy"]).toContain("'strict-dynamic'");
  await login(page, "devpilot-owner");
  const cookie = (await context.cookies()).find((item) => item.name === "devpilot_session")!;
  expect(cookie.httpOnly && cookie.secure && cookie.sameSite === "Strict").toBe(true);
  const write = { Origin: base };
  const state = readState();
  if (!state.documentId) {
    const content = readFileSync(path.join(root, "backend/README.md"), "utf8");
    const upload = await context.request.post("/api/proxy/devpilot/knowledge/documents", { headers: write, data: { project_id: "default", filename: "devpilot-runtime-guide.md", content } });
    expect(upload.ok()).toBe(true);
    state.documentId = (await upload.json()).id; saveState(state);
  }
  if (!state.indexReady) {
    const existing = await (await context.request.get("/api/proxy/devpilot/knowledge/index?project_id=default")).json();
    if (!existing.job && existing.index_status !== "ready" && !state.reindexRequested) {
      state.reindexRequested = true; saveState(state);
      const reindex = await context.request.post("/api/proxy/devpilot/knowledge/reindex", { headers: write, data: { project_id: "default" } });
      state.reindexHttpStatus = reindex.status(); saveState(state);
      expect([200, 202, 502, 503, 504]).toContain(reindex.status());
    }
    await expect.poll(async () => (await (await context.request.get("/api/proxy/devpilot/knowledge/index?project_id=default")).json()).index_status, { timeout: 150_000, intervals: [2000, 4000] }).toBe("ready");
    state.indexReady = true; saveState(state);
  }
  const search = await context.request.post("/api/proxy/devpilot/knowledge/search", { headers: write, data: { project_id: "default", query: "DevPilot Agno AgentOS 架构与模块职责", limit: 5 } });
  expect(search.ok()).toBe(true);
  expect((await search.json()).results.length).toBeGreaterThan(0);
  const mcp = await context.request.post("/api/proxy/devpilot/mcp/servers/project-readonly/check", { headers: write, data: { project_id: "default" } });
  expect(mcp.ok()).toBe(true);
  if (!state.taskId && state.submitted) {
    const tasks = await (await context.request.get("/api/proxy/devpilot/tasks?project_id=default&limit=20")).json();
    expect(tasks.items).toHaveLength(1);
    state.taskId = tasks.items[0].task_id; saveState(state);
  }
  if (!state.taskId) {
    await page.goto("/workspace?project=default");
    await page.getByLabel("研发任务内容").fill(process.env.DEVPILOT_REPO_SMOKE ? "请分析当前GitHub测试仓库最近提交和未解决Issue，结合项目知识库给出有来源的风险建议。仅进行只读分析，不创建Issue或其他外部动作。" : "请基于项目知识库分析工作流架构的可靠性风险，给出三条有来源的改进建议。只读分析，不创建任何外部动作。");
    state.submitted = true; saveState(state);
    const started = page.waitForResponse((response) => response.request().method() === "POST" && response.url().endsWith("/api/proxy/devpilot/tasks"));
    await page.getByRole("button", { name: "提交任务" }).click();
    const stream = await started;
    expect(stream.headers()["content-type"]).toContain("text/event-stream");
    state.taskId = stream.headers()["x-task-id"]; saveState(state);
  }
  expect(state.taskId).toBeTruthy();
  await expect.poll(async () => (await (await context.request.get(`/api/proxy/devpilot/tasks/${state.taskId}?project_id=default`)).json()).is_terminal, { timeout: 150_000, intervals: [3000, 5000] }).toBe(true);
  const task = await (await context.request.get(`/api/proxy/devpilot/tasks/${state.taskId}?project_id=default`)).json();
  const modelEvents = task.events.filter((event: { event_type?: string }) => event.event_type === "model_completed");
  expect(modelEvents.length).toBeGreaterThan(0);
  state.outcome = task.outcome; state.lifecycle = task.lifecycle; state.modelEvents = modelEvents.length; saveState(state);
  await page.goto(`/workspace?project=default&task=${state.taskId}`);
  await expect(page.getByTestId("active-task-id")).toHaveText(state.taskId);
  await expect(page.getByTestId("task-state")).toContainText("已完成", { timeout: 30_000 });
  await page.reload();
  await expect(page.getByTestId("active-task-id")).toHaveText(state.taskId);
  await expect(page.getByTestId("task-state")).toContainText("已完成", { timeout: 30_000 });
  await page.screenshot({ path: info.outputPath("cloud-workspace.png") });
  await page.goto("/observability?project=default&range=0");
  const tasks = await (await context.request.get("/api/proxy/devpilot/tasks?project_id=default&limit=1")).json();
  await expect(page.getByTestId("summary-tasks")).toHaveText(String(tasks.total));
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath("cloud-observability-mobile.png") });
  expect(errors).toEqual([]);
});

test("cloud identity isolation and logout replay rejection", async ({ page, context, playwright }) => {
  const state = readState();
  expect(state.taskId).toBeTruthy();
  await login(page, "devpilot-viewer");
  expect((await context.request.get(`/api/proxy/devpilot/tasks/${state.taskId}?project_id=default`)).status()).toBe(404);
  await expect(page.getByTestId("dashboard-pending")).toHaveText("无读取权限");
  const cookie = (await context.cookies()).find((item) => item.name === "devpilot_session")!;
  execFileSync("python", [path.join(root, "artifacts/cloud-deployment/remote.py"), "--command", "docker compose --project-directory /home/lq/apps/devpilot/current -f /home/lq/apps/devpilot/current/docker-compose.yml -f /home/lq/apps/devpilot/current/deploy/compose.server.yml --env-file /home/lq/apps/devpilot/current/deploy/.env restart frontend"], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
  await expect.poll(async () => (await context.request.get("/api/session/me")).status(), { timeout: 30_000 }).toBe(200);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(page).toHaveURL(/login/);
  const replay = await playwright.request.newContext({ baseURL: base, extraHTTPHeaders: { Cookie: `devpilot_session=${cookie.value}` } });
  expect((await replay.get("/api/session/me")).status()).toBe(401); await replay.dispose();
  await login(page, "devpilot-reviewer");
  await expect(page.getByTestId("dashboard-total")).toHaveText("无读取权限");
  await page.goto("/approvals");
  await expect(page.getByRole("heading", { name: "审批中心" })).toBeVisible();
});

test("cloud Memory CRUD and Knowledge pages use real API data in an isolated test identity", async ({ page, context }) => {
  await login(page, "deployment-check-r2");
  const headers = { Origin: base };
  const capture = await context.request.post("/api/proxy/devpilot/memories", { headers, data: { project_id: "default", message: "记住报告使用 Markdown" } });
  expect(capture.ok()).toBe(true);
  const records = (await capture.json()).memories;
  expect(records.length).toBeGreaterThan(0);
  const record = records[0];
  const changed = await context.request.patch(`/api/proxy/devpilot/memories/${record.id}`, { headers, data: { project_id: "default", value: "JSON" } });
  expect(changed.ok()).toBe(true);
  await page.goto("/memory");
  await expect(page.getByRole("region", { name: "记忆列表", exact: true }).locator(".memory-value")).toHaveText("JSON");
  const deleted = await context.request.delete(`/api/proxy/devpilot/memories/${record.id}?project_id=default`, { headers });
  expect(deleted.ok()).toBe(true);
  await page.getByRole("button", { name: "刷新记忆", exact: true }).click();
  await expect(page.getByText("JSON", { exact: true })).toHaveCount(0);
  await page.goto("/knowledge");
  await expect(page.getByText("devpilot-runtime-guide.md", { exact: true })).toBeVisible();
  await page.goto("/mcp");
  await expect(page.getByRole("heading", { name: "MCP 工具", exact: true })).toBeVisible();
});
