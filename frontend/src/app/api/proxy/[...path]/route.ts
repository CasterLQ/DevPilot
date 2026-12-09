import { businessRequestBodyLimit, isAllowedBusinessRequest, readJsonBody } from "@/lib/server/proxy-policy";
import { backendUrl, expireSession, forwardSessionCookies, isSameOriginRequest, publicUpstreamLocation, sessionCookieHeader, upstreamHeaders } from "@/lib/server/session";
import { writeRateLimit } from "@/lib/server/rate-limit";
import { userMessageForStatus } from "@/types/api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const write = !["GET", "HEAD"].includes(request.method);
  if ((request.headers.has("origin") || write) && !isSameOriginRequest(request)) {
    return Response.json({ error: "请求来源无效" }, { status: 403 });
  }
  const cookie = sessionCookieHeader(request);
  if (!cookie) return Response.json({ error: "登录已过期，请重新登录" }, { status: 401 });
  const { path } = await context.params;
  if (!isAllowedBusinessRequest(request.method, path)) return Response.json({ error: "请求路径无效" }, { status: 404 });
  let body: Uint8Array | undefined;
  if (write) {
    const quota = writeRateLimit(cookie);
    if (!quota.allowed) return Response.json({ error: "请求过于频繁，请稍后重试" }, { status: 429, headers: { "Retry-After": String(quota.retryAfter) } });
    const allowEmpty = path[1] === "tasks" || path[1] === "governance" || (request.method === "DELETE" && path[1] === "knowledge");
    const parsed = await readJsonBody(request, businessRequestBodyLimit(request.method, path), allowEmpty);
    if (parsed.error) return Response.json({ error: parsed.error === "too_large" ? "请求内容过大" : "请求格式无效" }, { status: parsed.error === "too_large" ? 413 : 400 });
    body = parsed.body.byteLength ? parsed.body : undefined;
  }
  const headers = upstreamHeaders(request);
  for (const name of ["Content-Type", "Idempotency-Key", "Last-Event-ID"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (write) {
    const csrf = request.headers.get("X-CSRF-TOKEN");
    if (!csrf) return Response.json({ error: "缺少 CSRF 校验信息，请重试" }, { status: 403 });
    headers.set("X-CSRF-TOKEN", csrf);
  }
  const target = backendUrl(`api/${path.map(encodeURIComponent).join("/")}`);
  target.search = new URL(request.url).search;
  try {
    const upstream = await fetch(target, {
      method: request.method, headers, body: body ? Buffer.from(body) : undefined,
      cache: "no-store", redirect: "error",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(path.at(-1) === "stream" ? 40_000 : 20_000)]),
    });
    const responseHeaders = new Headers({ "Cache-Control": "no-store, no-transform" });
    for (const name of ["content-type", "retry-after", "x-accel-buffering"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    forwardSessionCookies(upstream, responseHeaders);
    const location = upstream.headers.get("location");
    if (location) {
      const publicLocation = publicUpstreamLocation(location);
      if (publicLocation) responseHeaders.set("Location", publicLocation);
    }
    if (!upstream.ok) {
      let code: string | undefined;
      if (upstream.headers.get("content-type")?.includes("application/json")) {
        const payload = await upstream.json().catch(() => null);
        if (typeof payload?.code === "string" && /^[A-Z][A-Z0-9_]{0,95}$/.test(payload.code)) code = payload.code;
      } else { await upstream.body?.cancel(); }
      if (upstream.status === 401) expireSession(responseHeaders);
      return Response.json({ error: userMessageForStatus(upstream.status), ...(code ? { code } : {}) }, { status: upstream.status, headers: responseHeaders });
    }
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    const timedOut = error instanceof Error && error.name === "TimeoutError";
    return Response.json({ error: timedOut ? "后端请求超时" : "暂时无法连接 DevPilot 后端" }, { status: timedOut ? 504 : 502 });
  }
}
export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const DELETE = proxy;
export const OPTIONS = () => Response.json({ error: "Method not allowed" }, { status: 405, headers: { Allow: "GET, POST, PUT, DELETE" } });
