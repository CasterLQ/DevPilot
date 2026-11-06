import { describe, expect, it } from "vitest";

import { isAllowedBusinessRequest, isSafeBackendLocation, readJsonBody } from "@/lib/server/proxy-policy";

describe("BFF route allow-list", () => {
  it("allows precisely the fixed read-only MCP management methods", () => {
    for (const [method, path] of [
      ["GET", "devpilot/mcp/servers"], ["GET", "devpilot/mcp/calls"],
      ["GET", "devpilot/mcp/servers/project-readonly/tools"], ["POST", "devpilot/mcp/servers/project-readonly/check"],
    ]) expect(isAllowedBusinessRequest(method, path.split("/"))).toBe(true);
    for (const [method, path] of [
      ["POST", "devpilot/mcp/servers"], ["POST", "devpilot/mcp/calls"],
      ["GET", "devpilot/mcp/servers/project-readonly/check"], ["POST", "devpilot/mcp/servers/project-readonly/tools"],
      ["POST", "devpilot/mcp/servers/project-readonly/call"], ["GET", "devpilot/mcp/servers/unknown/tools"],
    ]) expect(isAllowedBusinessRequest(method, path.split("/"))).toBe(false);
  });
  it("allows only the reviewed business method/path pairs", () => {
    expect(isAllowedBusinessRequest("POST", ["devpilot", "tasks"])).toBe(true);
    expect(isAllowedBusinessRequest("GET", ["devpilot", "me"])).toBe(true);
    expect(isAllowedBusinessRequest("GET", ["devpilot", "tasks", "task-1", "events"])).toBe(true);
    expect(isAllowedBusinessRequest("POST", ["devpilot", "tasks", "task-1", "events"])).toBe(false);
    expect(isAllowedBusinessRequest("POST", ["devpilot", "approvals", "id-1", "decision"])).toBe(true);
    expect(isAllowedBusinessRequest("POST", ["devpilot", "me"])).toBe(false);
    expect(isAllowedBusinessRequest("GET", ["config"])).toBe(false);
    expect(isAllowedBusinessRequest("POST", ["devpilot", "admin"])).toBe(false);
  });

  it("rejects dot segments and encoded path separators before URL normalization", () => {
    for (const segment of [".", "..", "%2e%2e", "a/b", "a\\b", "%2fadmin"]) {
      expect(isAllowedBusinessRequest("GET", ["devpilot", "tasks", segment])).toBe(false);
    }
  });

  it("enforces bounded JSON request bodies and rejects malformed JSON", async () => {
    expect((await readJsonBody(new Request("https://app.test/api", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{bad",
    }))).error).toBe("invalid_json");
    expect((await readJsonBody(new Request("https://app.test/api", {
      method: "POST", headers: { "Content-Type": "text/plain" }, body: "{}",
    }))).error).toBe("content_type");
    expect((await readJsonBody(new Request("https://app.test/api", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ payload: "x".repeat(1024) }),
    }), 32)).error).toBe("too_large");
    const parsed = await readJsonBody(new Request("https://app.test/api", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    }));
    expect(parsed.error).toBeNull();
    if (!parsed.error) expect([...parsed.body]).toEqual([...new TextEncoder().encode("{}")]);
  });

  it("only permits same-origin Location values to be returned to the browser", () => {
    expect(isSafeBackendLocation("/devpilot/tasks/1", "http://backend:7777/devpilot/tasks/1", "http://backend:7777")).toBe("/devpilot/tasks/1");
    expect(isSafeBackendLocation("http://attacker.test/steal", "http://backend:7777", "http://backend:7777")).toBeNull();
  });
});
