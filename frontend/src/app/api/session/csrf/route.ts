import { backendUrl, expireSession, forwardSessionCookies, sessionCookieHeader, upstreamHeaders } from "@/lib/server/session";

export const runtime = "nodejs";
export async function GET(request: Request) {
  if (!sessionCookieHeader(request)) return Response.json({ error: "登录已过期，请重新登录" }, { status: 401 });
  try {
    const upstream = await fetch(backendUrl("api/v1/auth/csrf"), {
      headers: upstreamHeaders(request), cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
    });
    const headers = new Headers({ "Cache-Control": "no-store" });
    forwardSessionCookies(upstream, headers);
    if (!upstream.ok) {
      if (upstream.status === 401) expireSession(headers);
      await upstream.body?.cancel();
      return Response.json({ error: "无法获取请求校验信息" }, { status: upstream.status, headers });
    }
    const value = await upstream.json();
    if (typeof value.token !== "string" || !value.token || value.header_name !== "X-CSRF-TOKEN") throw new Error("Invalid CSRF response");
    return Response.json({ token: value.token, header_name: value.header_name }, { headers });
  } catch { return Response.json({ error: "暂时无法获取请求校验信息" }, { status: 502 }); }
}
