import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ token: null as string | null }));
vi.mock("@/lib/server/web-session-store", () => ({
  readWebSession: () => state.token ? { token: state.token, expiresAt: Date.now() + 60_000 } : null,
  revokeWebSession: vi.fn(),
  consumeRateLimit: () => ({ allowed: true, retryAfter: 0 }),
}));

vi.mock("next/headers", () => ({ cookies: async () => ({ get: () => ({ value: "session-cookie" }) }) }));
vi.mock("@/lib/server/session", () => ({
  backendUrl: (path: string) => new URL(path, "http://backend:7777/"),
  decryptSession: () => state.token ? { token: state.token, expiresAt: Date.now() + 60_000 } : null,
  isSameOriginRequest: (request: Request) => request.headers.get("origin") === new URL(request.url).origin,
  SESSION_COOKIE: "devpilot_session",
  sessionCookieOptions: () => ({ httpOnly: true, path: "/" }),
}));

import { GET, POST } from "@/app/api/proxy/[...path]/route";

afterEach(() => {
  state.token = null;
  vi.unstubAllGlobals();
});

const context = { params: Promise.resolve({ path: ["devpilot", "tasks"] }) };
const taskContext = { params: Promise.resolve({ path: ["devpilot", "tasks", "task-1"] }) };
const memoryContext = { params: Promise.resolve({ path: ["devpilot", "memories", "memory-1"] }) };
const eventsContext = { params: Promise.resolve({ path: ["devpilot", "tasks", "task-1", "events"] }) };

describe("BFF proxy boundary", () => {
  it("accepts a browser's zero-byte readable stream for a bodyless resume", async () => {
    state.token = "server-only-token";
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}"));
    vi.stubGlobal("fetch", fetchMock);
    const stream = new ReadableStream({ start(controller) { controller.close(); } });
    const request = new Request("http://app.test/api/proxy/devpilot/tasks/task-1/resume", {
      method: "POST", headers: { Origin: "http://app.test", "Content-Length": "0" }, body: stream, duplex: "half",
    } as RequestInit);
    const response = await POST(request, { params: Promise.resolve({ path: ["devpilot", "tasks", "task-1", "resume"] }) });
    expect(response.status).toBe(200);
    expect(fetchMock.mock.calls[0]?.[1]?.body).toBeUndefined();
  });
  it("rejects requests without a session before contacting the backend", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const response = await GET(new Request("http://app.test/api/proxy/devpilot/me"), context);
    expect(response.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects forged origins and malformed writes", async () => {
    state.token = "server-only-token";
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const forged = await POST(new Request("http://app.test/api/proxy/devpilot/tasks", {
      method: "POST", headers: { Origin: "https://attacker.test", "Content-Type": "application/json" }, body: "{}",
    }), context);
    expect(forged.status).toBe(403);
    const malformed = await POST(new Request("http://app.test/api/proxy/devpilot/tasks", {
      method: "POST", headers: { Origin: "http://app.test", "Content-Type": "application/json" }, body: "{bad",
    }), context);
    expect(malformed.status).toBe(400);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("keeps intentionally bodyless delete requests compatible", async () => {
    state.token = "server-only-token";
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await (await import("@/app/api/proxy/[...path]/route")).DELETE(new Request("http://app.test/api/proxy/devpilot/memories/memory-1", {
      method: "DELETE", headers: { Origin: "http://app.test" },
    }), memoryContext);
    expect(response.status).toBe(200);
    expect(fetchMock.mock.calls[0]?.[1]?.body).toBeUndefined();
  });

  it("forwards event cursors and returns only the reviewed streaming headers", async () => {
    state.token = "server-only-token";
    const fetchMock = vi.fn().mockResolvedValue(new Response("data: {}\n\n", { status: 200, headers: {
      "Content-Type": "text/event-stream", "X-Task-ID": "task-1", "Retry-After": "3", "X-Accel-Buffering": "no",
      Location: "http://backend:7777/devpilot/tasks/task-1",
    } }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await GET(new Request("http://app.test/api/proxy/devpilot/tasks/task-1/events?project_id=p1", {
      headers: { Origin: "http://app.test", Accept: "text/event-stream", "Last-Event-ID": "event-4", "X-Task-ID": "task-1" },
    }), eventsContext);
    const upstreamHeaders = fetchMock.mock.calls[0]?.[1]?.headers as Headers;
    expect(upstreamHeaders.get("Last-Event-ID")).toBe("event-4");
    expect(upstreamHeaders.get("X-Task-ID")).toBe("task-1");
    expect(response.headers.get("X-Task-ID")).toBe("task-1");
    expect(response.headers.get("Retry-After")).toBe("3");
    expect(response.headers.get("X-Accel-Buffering")).toBe("no");
    expect(response.headers.get("Location")).toBe("/devpilot/tasks/task-1");
  });

  it("converts upstream timeouts to a bounded 504 response", async () => {
    state.token = "server-only-token";
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("private timeout detail", "TimeoutError")));
    const response = await GET(new Request("http://app.test/api/proxy/devpilot/tasks/task-1", {
      headers: { Origin: "http://app.test" },
    }), taskContext);
    expect(response.status).toBe(504);
    expect(await response.text()).not.toContain("private timeout detail");
  });

  it("maps upstream failures without exposing bearer tokens or stack traces", async () => {
    state.token = "server-only-token";
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      detail: "server-only-token", traceback: "Traceback: private stack",
    }), { status: 500, headers: { "Content-Type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    const response = await POST(new Request("http://app.test/api/proxy/devpilot/tasks", {
      method: "POST", headers: { Origin: "http://app.test", "Content-Type": "application/json" }, body: "{}",
    }), context);
    const body = await response.text();
    expect(response.status).toBe(500);
    expect(fetchMock.mock.calls[0]?.[1]?.headers.get("Authorization")).toBe("Bearer server-only-token");
    expect(body).not.toContain("server-only-token");
    expect(body).not.toContain("private stack");
  });

  it.each([401, 403, 404, 409])("preserves upstream authorization/conflict status %i with a safe message", async (status) => {
    state.token = "server-only-token";
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "private upstream text" }), { status })));
    const response = await GET(new Request("http://app.test/api/proxy/devpilot/tasks/task-1", { headers: { Origin: "http://app.test" } }), taskContext);
    const body = await response.text();
    expect(response.status).toBe(status);
    expect(body).not.toContain("private upstream text");
    if (status === 401) expect(response.headers.get("set-cookie")).toContain("Max-Age=0");
  });
});
