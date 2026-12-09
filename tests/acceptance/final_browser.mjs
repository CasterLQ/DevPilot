import { createRequire } from "node:module";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { randomUUID, createHash } from "node:crypto";
import { tmpdir } from "node:os";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const require = createRequire(path.join(root, "frontend/package.json"));
const { chromium, expect } = require("@playwright/test");
const token = (await readFile(path.join(root, "deploy/m1/runtime/final-browser-token.txt"), "utf8")).trim();
const project = process.env.DEVPILOT_INTEGRATION_PROJECT;
if (!project?.startsWith("final-")) throw new Error("Set DEVPILOT_INTEGRATION_PROJECT to a prepared final-* fixture project");
const suffix = randomUUID().slice(0, 8);
const output = path.join(tmpdir(), "devpilot-final-browser-" + suffix);
await mkdir(output, { recursive: true });
const evidence = { date: "2026-11-17", project_id: project, checks: [], page_errors: [], paid_model_calls: 0, real_github_writes: 0 };
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ baseURL: "http://localhost:3000", viewport: { width: 1440, height: 1000 } });
const page = await context.newPage();
page.setDefaultTimeout(30000);
page.on("pageerror", (error) => evidence.page_errors.push(error.message));
let csrf, filename, memory, receipt, cancelReceipt, uploaded = false, loggedIn = false;
const mark = (name) => { evidence.checks.push(name); console.log("PASS " + name); };
const waitResponse = (pathname, method) => page.waitForResponse(r => new URL(r.url()).pathname === pathname && r.request().method() === method);
async function api(route, body, method = body === undefined ? "GET" : "POST", expected = 200) {
  if (method === "DELETE" && route.startsWith("/conversations/") && body === undefined) body = {};
  const response = await context.request.fetch("/api/proxy/v1" + route, {
    method, data: body, headers: { Origin: "http://localhost:3000", ...(method === "GET" ? {} : { "X-CSRF-TOKEN": csrf, "Idempotency-Key": randomUUID() }) }, timeout: 30000,
  });
  if (response.status() !== expected) throw new Error(`${method} ${route}: ${response.status()} ${await response.text()}`);
  return response.json();
}
async function jobDone(job) {
  let final;
  await expect.poll(async () => {
    final = await api("/knowledge/jobs/" + job.job_id);
    return final.status;
  }, { timeout: 120000, intervals: [1000, 2000] }).toMatch(/^(SUCCEEDED|FAILED)$/);
  expect(final.status, JSON.stringify(final)).toBe("SUCCEEDED");
  return final;
}
async function terminal(taskId) {
  let state;
  await expect.poll(async () => {
    state = await api("/tasks/" + taskId);
    return state.lifecycle;
  }, { timeout: 90000, intervals: [500, 1000] }).toMatch(/^(SUCCEEDED|FAILED|CANCELLED)$/);
  return state;
}
async function screenshot(name) { await page.screenshot({ path: path.join(output, name + ".png"), fullPage: true }); }

try {
  expect((await context.request.get("/api/ready")).status()).toBe(200);
  await page.goto("/login");
  await page.getByLabel("访问令牌", { exact: true }).fill(token);
  await page.getByRole("button", { name: "安全登录" }).click();
  await expect(page).toHaveURL(/dashboard/, { timeout: 30000 });
  loggedIn = true;
  csrf = (await (await context.request.get("/api/session/csrf")).json()).token;
  const identity = await api("/me");
  expect(identity.projects.some(p => p.project_id === project && p.role === "ADMIN")).toBe(true);
  await page.getByRole("complementary", { name: "应用侧边栏", exact: true }).getByRole("combobox", { name: "授权项目", exact: true }).selectOption(project);
  mark("browser_login_csrf_and_authorized_project");

  await page.goto("/memory?project=" + encodeURIComponent(project));
  const key = "final-integration-" + suffix;
  await page.getByLabel("记忆名称", { exact: true }).fill(key);
  await page.getByLabel("记忆内容", { exact: true }).fill("本条仅用于最终联调，完成后删除。");
  const createdResponse = waitResponse("/api/proxy/v1/memory", "POST");
  await page.getByRole("button", { name: "保存记忆", exact: true }).click();
  memory = await (await createdResponse).json();
  expect(memory.version).toBe(1);
  const article = page.getByRole("article", { name: "记忆 " + key, exact: true });
  await expect(article).toBeVisible();
  await article.getByRole("button", { name: "编辑", exact: true }).click();
  await page.getByLabel("新的记忆内容").fill("最终联调已通过保存，核对版本后删除。");
  const updatedResponse = waitResponse("/api/proxy/v1/memory/" + memory.id, "PUT");
  await page.getByRole("button", { name: "确认保存", exact: true }).click();
  memory = await (await updatedResponse).json();
  expect(memory.version).toBe(2);
  await expect(article).toContainText("最终联调已通过保存");
  await api("/memory/" + memory.id, { project_id: project, request_id: "stale-" + suffix, kind: "project_fact", key,
    value: "旧版本不能覆盖", scope: "project", expected_version: 1 }, "PUT", 409);
  await screenshot("memory-versioned");
  await article.getByRole("button", { name: "删除", exact: true }).click();
  await page.getByRole("button", { name: "确认删除", exact: true }).click();
  await expect(article).toHaveCount(0);
  memory = null;
  mark("browser_memory_create_edit_stale_version_409_delete");

  await page.goto("/knowledge?project=" + encodeURIComponent(project));
  await expect(page.getByRole("heading", { name: "知识管理", exact: true })).toBeVisible();
  filename = "final-integration-" + suffix + ".md";
  const marker = "星河联调" + suffix;
  const content = `# DevPilot 最终联调\n${marker}：Java 控制面通过 RabbitMQ 调度 Python Agno 引擎。\n文档完成检索与任务联调后删除。\n`;
  await page.getByLabel("上传项目文档", { exact: true }).setInputFiles({ name: filename, mimeType: "text/markdown", buffer: Buffer.from(content) });
  const uploadResponse = waitResponse("/api/proxy/v1/knowledge/documents", "POST");
  await page.getByRole("button", { name: "上传文档", exact: true }).click();
  const upload = await (await uploadResponse).json();
  evidence.upload_job_id = upload.job_id;
  uploaded = true;
  await jobDone(upload);
  evidence.published_knowledge_version = (await api("/knowledge/index?project_id=" + encodeURIComponent(project))).knowledge_version;
  const document = await api("/knowledge/documents/" + filename + "?project_id=" + encodeURIComponent(project));
  expect(document.content).toBe(content);
  expect(document.content_hash).toBe(createHash("sha256").update(content).digest("hex"));
  await expect(page.getByRole("article", { name: "文档 " + filename, exact: true })).toBeVisible();
  await page.getByLabel("检索问题", { exact: true }).fill(marker);
  const searchResponse = waitResponse("/api/proxy/v1/knowledge/search", "POST");
  await page.getByRole("button", { name: "检索测试", exact: true }).click();
  const search = await (await searchResponse).json();
  expect(search.items.some(item => item.source === filename && item.content.includes(marker))).toBe(true);
  await screenshot("knowledge-search");
  mark("browser_upload_publish_full_hash_and_new_document_search");

  const discovery = await api("/mcp/servers/project-readonly/check", { project_id: project });
  expect(discovery.status).toBe("ok");
  expect(discovery.tool_count).toBe(6);
  expect((await api("/mcp/servers?project_id=" + encodeURIComponent(project))).servers[0].last_check.status).toBe("ok");
  mark("real_readonly_mcp_discovery_and_persisted_check");

  await page.goto("/workspace?project=" + encodeURIComponent(project));
  const goal = `最终联调 ${suffix}：结合项目知识与只读工具分析 DevPilot 架构，关注刚发布的 ${marker}，仅生成带来源的报告。`;
  await page.getByLabel("研发任务内容").fill(goal);
  const submittedResponse = waitResponse("/api/proxy/v1/tasks", "POST");
  await page.getByRole("button", { name: "提交任务", exact: true }).click();
  receipt = await (await submittedResponse).json();
  const state = await terminal(receipt.task_id);
  expect(state.lifecycle).toBe("SUCCEEDED");
  expect(state.task_completed).toBe(true);
  expect(state.event_coverage).toBe("complete");
  await expect(page.getByTestId("task-state")).toHaveText("已完成", { timeout: 45000 });
  await expect(page.getByRole("button", { name: "复制报告", exact: true })).toBeVisible();
  const reportResponse = await context.request.get("/api/proxy/v1/tasks/" + receipt.task_id + "/report");
  const reportBytes = await reportResponse.body();
  expect(createHash("sha256").update(reportBytes).digest("hex")).toBe(state.report_ref.sha256);
  evidence.report_sha256 = state.report_ref.sha256;
  evidence.task_id = receipt.task_id;
  evidence.execution_id = receipt.execution_id;
  evidence.session_id = receipt.session_id;
  await page.reload();
  await expect(page.getByRole("button", { name: "复制报告", exact: true })).toBeVisible({ timeout: 45000 });
  await expect(page.getByLabel("对话记录").getByText(goal, { exact: true })).toHaveCount(1);
  await screenshot("workspace-completed-reloaded");
  mark("browser_submit_mq_agno_report_stream_and_refresh_without_duplicate_turn");

  const diagnostics = await api("/ops/diagnostics?project_id=" + encodeURIComponent(project));
  expect(diagnostics.quota.window).toBe("UTC_calendar_day");
  expect(diagnostics.dlq.project_message_count).toBeNull();
  const history = await api("/mcp/calls?project_id=" + encodeURIComponent(project) + "&task_id=" + receipt.task_id);
  expect(history.total).toBeGreaterThan(0);
  evidence.mcp_task_calls = history.total;
  mark("task_tools_history_quota_and_scoped_diagnostics");

  cancelReceipt = await api("/tasks", { project_id: project, message: "final-cancel-" + suffix }, "POST", 202);
  await api("/tasks/" + cancelReceipt.task_id + "/cancel", {}, "POST");
  const cancelled = await terminal(cancelReceipt.task_id);
  evidence.cancel_task_id = cancelReceipt.task_id;
  evidence.cancel_lifecycle = cancelled.lifecycle;
  expect(cancelled.lifecycle).toBe("CANCELLED");
  expect(cancelled.task_completed).toBe(false);
  await api("/conversations/" + cancelReceipt.session_id + "?project_id=" + encodeURIComponent(project), undefined, "DELETE");
  cancelReceipt = null;
  mark("bff_cancel_reaches_authoritative_cancelled_and_history_cleanup");

  await page.locator('.session-history-row[data-active="true"]').getByRole("button", { name: /^删除会话 / }).click();
  await page.getByRole("button", { name: "确认删除", exact: true }).click();
  await expect(page).not.toHaveURL(new RegExp(receipt.session_id));
  await api("/tasks?project_id=" + encodeURIComponent(project) + "&session_id=" + receipt.session_id, undefined, "GET", 404);
  expect((await api("/tasks/" + receipt.task_id)).lifecycle).toBe("SUCCEEDED");
  receipt = null;
  mark("browser_delete_conversation_hides_history_and_retains_task_report");

  await page.goto("/knowledge?project=" + encodeURIComponent(project));
  const published = page.getByRole("article", { name: "文档 " + filename, exact: true });
  await expect(published).toBeVisible();
  await published.getByRole("button", { name: "删除文档", exact: true }).click();
  const deletionResponse = waitResponse("/api/proxy/v1/knowledge/documents/" + filename, "DELETE");
  await page.getByRole("button", { name: "确认删除文档", exact: true }).click();
  await jobDone(await (await deletionResponse).json());
  await expect(published).toHaveCount(0);
  uploaded = false;
  expect((await api("/knowledge/index?project_id=" + encodeURIComponent(project))).blocked).toBe(false);
  mark("browser_document_delete_publish_and_unblocked_project");

  for (const route of ["/mcp", "/quota", "/diagnostics", "/approvals"]) {
    await page.goto(route + "?project=" + encodeURIComponent(project));
    await expect(page.getByRole("main")).toBeVisible();
    expect(await page.getByRole("main").innerText()).not.toMatch(/Application error|客户端异常|暂时无法读取账户/);
  }
  mark("mcp_quota_diagnostics_approval_pages_render_with_current_capabilities");
  const priorCookies = await context.cookies();
  const sessionCookie = priorCookies.find(item => item.name === "SESSION");
  expect(sessionCookie).toBeTruthy();
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await expect(page).toHaveURL(/login/);
  if (sessionCookie) await context.addCookies([sessionCookie]);
  expect((await context.request.get("/api/session/me")).status()).toBe(401);
  loggedIn = false;
  expect(evidence.page_errors).toEqual([]);
  mark("browser_logout_invalidates_original_cookie_no_page_errors");
  evidence.success = true;
} catch (error) {
  evidence.success = false;
  evidence.error = String(error.stack ?? error).replaceAll(token, "[redacted]");
  if (loggedIn) await screenshot("failure").catch(() => {});
  console.error(evidence.error);
  process.exitCode = 1;
} finally {
  if (loggedIn && csrf) {
    if (memory?.id) await api("/memory/" + memory.id, { project_id: project, request_id: "cleanup-" + suffix, expected_version: memory.version }, "DELETE").catch(() => {});
    for (const pending of [receipt, cancelReceipt]) if (pending?.session_id) await api("/conversations/" + pending.session_id + "?project_id=" + encodeURIComponent(project), undefined, "DELETE").catch(() => {});
    if (uploaded && filename) {
      try { await jobDone(await api("/knowledge/documents/" + filename + "?project_id=" + encodeURIComponent(project), undefined, "DELETE", 202)); uploaded = false; }
      catch (error) { evidence.cleanup_error = String(error.message); }
    }
    await context.request.delete("/api/session", { headers: { Origin: "http://localhost:3000", "X-CSRF-TOKEN": csrf } }).catch(() => {});
  }
  evidence.output_directory = output;
  await writeFile(path.join(output, "result.json"), JSON.stringify(evidence, null, 2) + "\n");
  await writeFile(path.join(root, "deploy/m1/runtime/final-browser-latest.json"), JSON.stringify(evidence, null, 2) + "\n");
  await browser.close();
  console.log("Evidence: " + output);
}
