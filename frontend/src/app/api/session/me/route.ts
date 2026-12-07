import { backendUrl, expireSession, forwardSessionCookies, sessionCookieHeader, upstreamHeaders } from "@/lib/server/session";
import { ControlIdentitySchema } from "@/types/identity";

export const runtime = "nodejs";
export async function GET(request: Request) {
  if (!sessionCookieHeader(request)) return Response.json({ error: "登录已过期，请重新登录" }, { status: 401 });
  try {
    const upstream = await fetch(backendUrl("api/v1/me"), {
      headers: upstreamHeaders(request), cache: "no-store", redirect: "error", signal: AbortSignal.timeout(8000),
    });
    const headers = new Headers({ "Cache-Control": "no-store", "Content-Type": "application/json" });
    forwardSessionCookies(upstream, headers);
    if (!upstream.ok) {
      await upstream.body?.cancel();
      if (upstream.status === 401) expireSession(headers);
      return Response.json({ error: upstream.status === 401 ? "登录已过期，请重新登录" : "当前身份暂不可用" }, { status: upstream.status, headers });
    }
    return Response.json(ControlIdentitySchema.parse(await upstream.json()), { headers });
  } catch { return Response.json({ error: "暂时无法读取账户信息" }, { status: 502 }); }
}
