import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { isAllowedBusinessRequest, isSafeBackendLocation, readJsonBody } from "@/lib/server/proxy-policy";

import {
  backendUrl,
  decryptSession,
  isSameOriginRequest,
  SESSION_COOKIE,
  sessionCookieOptions,
} from "@/lib/server/session";
import { userMessageForStatus } from "@/types/api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const methods = ["GET", "POST", "PATCH", "DELETE"] as const;

async function proxy(request: Request, context: { params: Promise<{ path: string[] }> }) {
  const origin = request.headers.get("origin");
  if ((origin && !isSameOriginRequest(request)) || (!origin && !["GET", "HEAD"].includes(request.method))) {
    return NextResponse.json({ error: "请求来源无效" }, { status: 403 });
  }
  const session = decryptSession((await cookies()).get(SESSION_COOKIE)?.value);
  if (!session) return NextResponse.json({ error: "登录已过期，请重新登录" }, { status: 401 });

  const { path } = await context.params;
  if (!isAllowedBusinessRequest(request.method, path)) {
    return NextResponse.json({ error: "请求路径无效" }, { status: 404 });
  }
  let requestBody: Uint8Array | undefined;
  if (!["GET", "HEAD"].includes(request.method)) {
    const pathAllowsEmptyBody = request.method === "DELETE" || (request.method === "POST" && path.at(-1) === "resume");
    const parsedBody = await readJsonBody(request, undefined, pathAllowsEmptyBody);
    if (parsedBody.error) {
      const status = parsedBody.error === "too_large" ? 413 : 400;
      return NextResponse.json({ error: parsedBody.error === "too_large" ? "请求内容过大" : "请求格式无效" }, { status });
    }
    requestBody = parsedBody.body.byteLength ? parsedBody.body : undefined;
  }
  const pathname = path.join("/");
  if (!pathname.startsWith("devpilot/")) {
    return NextResponse.json({ error: "此 API 不开放给浏览器代理" }, { status: 404 });
  }

  const target = backendUrl(pathname);
  target.search = new URL(request.url).search;
  const headers = new Headers({
    Authorization: `Bearer ${session.token}`,
    Accept: request.headers.get("accept") ?? "application/json",
  });
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("Content-Type", contentType);
  const idempotencyKey = request.headers.get("idempotency-key");
  if (idempotencyKey) headers.set("Idempotency-Key", idempotencyKey);
  const taskId = request.headers.get("x-task-id");
  if (taskId && pathname.endsWith("/events")) headers.set("X-Task-ID", taskId);
  const lastEventId = request.headers.get("last-event-id");
  if (lastEventId && pathname.endsWith("/events")) headers.set("Last-Event-ID", lastEventId);

  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: requestBody ? Buffer.from(requestBody) : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(request.headers.get("accept")?.includes("text/event-stream") ? 180_000 : 20_000)]),
    });
    const responseHeaders = new Headers();
    for (const name of ["content-type", "cache-control", "x-task-id", "retry-after", "x-accel-buffering"]) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    const location = upstream.headers.get("location");
    if (location) {
      const sameOriginLocation = isSafeBackendLocation(location, request.url, backendUrl("/").origin);
      if (sameOriginLocation) responseHeaders.set("Location", sameOriginLocation);
    }
    responseHeaders.set("Cache-Control", "no-store, no-transform");
    if (!upstream.ok) {
      await upstream.body?.cancel().catch(() => undefined);
      const response = NextResponse.json({ error: userMessageForStatus(upstream.status) }, { status: upstream.status, headers: responseHeaders });
      if (upstream.status === 401) response.cookies.set(SESSION_COOKIE, "", { ...sessionCookieOptions(), maxAge: 0 });
      return response;
    }
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    const timedOut = typeof error === "object" && error !== null && "name" in error && error.name === "TimeoutError";
    return NextResponse.json({ error: timedOut ? "后端请求超时" : "暂时无法连接 DevPilot 后端" }, { status: timedOut ? 504 : 502, headers: { "Cache-Control": "no-store" } });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const OPTIONS = () => NextResponse.json({ error: "Method not allowed" }, { status: 405, headers: { Allow: methods.join(", ") } });
