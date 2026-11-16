import { NextResponse } from "next/server";
import { readBoundedRequestBody } from "@/lib/server/proxy-policy";
import { cookies } from "next/headers";
import { CurrentIdentitySchema } from "@/types/schemas";
import { createWebSession, revokeWebSession } from "@/lib/server/web-session-store";
import { loginRateLimit } from "@/lib/server/rate-limit";

import {
  backendUrl,
  isSameOriginRequest,
  SESSION_COOKIE,
  SESSION_MAX_AGE_SECONDS,
  sessionCookieOptions,
} from "@/lib/server/session";

export const runtime = "nodejs";

function loginFailure(request: Request, reason: string) {
  const response = NextResponse.redirect(new URL(`/login?error=${reason}`, process.env.APP_ORIGIN ?? request.url), 303);
  response.headers.set("Cache-Control", "no-store");
  return response;
}

export async function POST(request: Request) {
  if (!isSameOriginRequest(request)) {
    return loginFailure(request, "origin");
  }
  const quota = loginRateLimit(request);
  if (!quota.allowed) {
    const response = loginFailure(request, "rate");
    response.headers.set("Retry-After", String(quota.retryAfter));
    return response;
  }
  const contentType = request.headers.get("content-type") ?? "";
  if (!/^(multipart\/form-data|application\/x-www-form-urlencoded)(;|$)/i.test(contentType)) {
    return loginFailure(request, "request");
  }
  const formBody = await readBoundedRequestBody(request, 4096);
  if (!formBody) return loginFailure(request, "request");

  let token: string;
  try {
    const form = await new Request(request.url, { method: "POST", headers: { "Content-Type": contentType }, body: Buffer.from(formBody) }).formData();
    token = form.get("token")?.toString().trim() ?? "";
  } catch {
    return loginFailure(request, "request");
  }
  if (!token || token.length > 1024) {
    return loginFailure(request, "token");
  }

  try {
    const probe = await fetch(backendUrl("devpilot/me"), {
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json" },
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    if (probe.status === 401 || probe.status === 403) {
      return loginFailure(request, "credentials");
    }
    if (!probe.ok) {
      return loginFailure(request, "backend");
    }

    const identity = CurrentIdentitySchema.parse(await probe.json());
    const previous = (await cookies()).get(SESSION_COOKIE)?.value;
    const id = createWebSession({ token, userId: identity.user_id, expiresAt: Date.now() + SESSION_MAX_AGE_SECONDS * 1000 }, previous);
    const response = NextResponse.redirect(new URL("/dashboard", process.env.APP_ORIGIN ?? request.url), 303);
    response.cookies.set(SESSION_COOKIE, id, sessionCookieOptions());
    response.headers.set("Cache-Control", "no-store");
    return response;
  } catch {
    return loginFailure(request, "backend");
  }
}

export async function DELETE(request: Request) {
  if (!isSameOriginRequest(request)) {
    return NextResponse.json({ error: "退出请求来源无效" }, { status: 403 });
  }
  revokeWebSession((await cookies()).get(SESSION_COOKIE)?.value);
  const response = NextResponse.json({ ok: true });
  response.cookies.set(SESSION_COOKIE, "", { ...sessionCookieOptions(), maxAge: 0 });
  response.headers.set("Cache-Control", "no-store");
  return response;
}
