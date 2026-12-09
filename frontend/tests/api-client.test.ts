import { afterEach, expect, it, vi } from "vitest";
import { apiFetch } from "@/services/api-client";

afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("discards an aborted request's late 401 before emitting a global session expiry", async () => {
  const controller = new AbortController();
  const dispatch = vi.spyOn(window, "dispatchEvent");
  vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => {
    controller.abort();
    return new Response("{}", { status: 401 });
  }));
  await expect(apiFetch("/api/proxy/devpilot/approvals", { signal: controller.signal })).rejects.toMatchObject({ name: "AbortError" });
  expect(dispatch.mock.calls.filter(([event]) => event.type === "devpilot:session-expired")).toHaveLength(0);
});

it("emits session expiry for a current request's 401", async () => {
  const dispatch = vi.spyOn(window, "dispatchEvent");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", { status: 401 })));
  const response = await apiFetch("/api/proxy/devpilot/approvals", { signal: new AbortController().signal });
  expect(response.status).toBe(401);
  expect(dispatch.mock.calls.filter(([event]) => event.type === "devpilot:session-expired")).toHaveLength(1);
});

it("gets session CSRF before a Java mutation and forwards its header", async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ token: "csrf-test", header_name: "X-CSRF-TOKEN" }))
    .mockResolvedValueOnce(Response.json({ ok: true }));
  vi.stubGlobal("fetch", fetch);
  await apiFetch("/api/proxy/v1/tasks", { method: "POST", body: "{}" });
  expect(fetch.mock.calls[0][0]).toBe("/api/session/csrf");
  expect(fetch.mock.calls[1][1].headers.get("X-CSRF-TOKEN")).toBe("csrf-test");
});
