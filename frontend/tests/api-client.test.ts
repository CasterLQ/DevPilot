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
