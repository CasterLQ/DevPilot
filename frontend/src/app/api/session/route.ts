import { NextResponse } from "next/server";
import { readBoundedRequestBody } from "@/lib/server/proxy-policy";
import { backendUrl, expireSession, forwardSessionCookies, isSameOriginRequest, sessionCookieHeader, upstreamHeaders } from "@/lib/server/session";

import { loginRateLimit } from "@/lib/server/rate-limit";

export const runtime = "nodejs";

function loginRedirect(request: Request, error?: string) {
  const pathname = error ? `/login?error=${error}` : "/dashboard";
  const response = NextResponse.redirect(new URL(pathname, process.env.APP_ORIGIN ?? request.url), 303);
  response.headers.set("Cache-Control", "no-store");
  return response;
}

export async function POST(request: Request) {
  if (!isSameOriginRequest(request)) return loginRedirect(request, "origin");
  const quota = loginRateLimit(request);
  if (!quota.allowed) {
    const response = loginRedirect(request, "rate");
    response.headers.set("Retry-After", String(quota.retryAfter));
    return response;
  }
  const contentType = request.headers.get("content-type") ?? "";
  if (!/^(multipart\/form-data|application\/x-www-form-urlencoded)(;|$)/i.test(contentType)) return loginRedirect(request, "request");
  const body = await readBoundedRequestBody(request, 4096);
  if (!body) return loginRedirect(request, "request");
  let token: string;
  try {
    const form = await new Request(request.url, { method: "POST", headers: { "Content-Type": contentType }, body: Buffer.from(body) }).formData();
    token = form.get("token")?.toString().trim() ?? "";
  } catch { return loginRedirect(request, "request"); }
  if (!token || token.length > 1024) return loginRedirect(request, "token");
  try {
    const headers = upstreamHeaders(request);
    headers.set("Authorization", `Bearer ${token}`);
    const upstream = await fetch(backendUrl("api/v1/auth/session"), {
      method: "POST", headers, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
    });
    if (!upstream.ok) {
      await upstream.body?.cancel();
      return loginRedirect(request, [401, 403].includes(upstream.status) ? "credentials" : upstream.status === 429 ? "rate" : "backend");
    }
    const response = loginRedirect(request);
    forwardSessionCookies(upstream, response.headers);
    await upstream.body?.cancel();
    if (!response.headers.getSetCookie().length) return loginRedirect(request, "backend");
    return response;
  } catch { return loginRedirect(request, "backend"); }
}

export async function DELETE(request: Request) {
  if (!isSameOriginRequest(request)) return NextResponse.json({ error: "退出请求来源无效" }, { status: 403 });
  if (!sessionCookieHeader(request)) {
    const response = NextResponse.json({ ok: true });
    expireSession(response.headers);
    return response;
  }
  try {
    const headers = upstreamHeaders(request);
    const csrf = request.headers.get("x-csrf-token");
    if (!csrf) return NextResponse.json({ error: "缺少 CSRF 校验信息，请重试" }, { status: 403 });
    headers.set("X-CSRF-TOKEN", csrf);
    const upstream = await fetch(backendUrl("api/v1/auth/session"), {
      method: "DELETE", headers, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
    });
    const ok = upstream.ok || upstream.status === 401;
    const response = NextResponse.json(ok ? { ok: true } : { error: "退出未完成，请重试" }, { status: ok ? 200 : upstream.status });
    forwardSessionCookies(upstream, response.headers);
    if (ok) expireSession(response.headers);
    response.headers.set("Cache-Control", "no-store");
    await upstream.body?.cancel();
    return response;
  } catch { return NextResponse.json({ error: "暂时无法退出，请重试" }, { status: 502 }); }
}
