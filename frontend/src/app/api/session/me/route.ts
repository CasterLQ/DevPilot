import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { readWebSession, revokeWebSession } from "@/lib/server/web-session-store";

import {
  backendUrl,
  SESSION_COOKIE,
  sessionCookieOptions,
} from "@/lib/server/session";

export const runtime = "nodejs";

export async function GET() {
  const cookieStore = await cookies();
  const id = cookieStore.get(SESSION_COOKIE)?.value;
  const session = readWebSession(id);
  if (!session) {
    return NextResponse.json({ error: "登录已过期，请重新登录" }, { status: 401 });
  }

  try {
    const response = await fetch(backendUrl("devpilot/me"), {
      headers: { Authorization: `Bearer ${session.token}`, Accept: "application/json" },
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) {
      const result = NextResponse.json({ error: response.status === 401 ? "登录已过期，请重新登录" : "当前身份暂不可用" }, { status: response.status === 401 ? 401 : response.status });
      if (response.status === 401) {
        revokeWebSession(id);
        result.cookies.set(SESSION_COOKIE, "", { ...sessionCookieOptions(), maxAge: 0 });
      }
      result.headers.set("Cache-Control", "no-store");
      return result;
    }
    const body = await response.json() as { user_id: string; projects: { project_id: string; roles: string[] }[] };
    return NextResponse.json(body, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return NextResponse.json({ error: "暂时无法连接 DevPilot 后端" }, { status: 502, headers: { "Cache-Control": "no-store" } });
  }
}
