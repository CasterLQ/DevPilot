import { checkWebSessionStore } from "@/lib/server/web-session-store";
import { backendUrl } from "@/lib/server/session";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export async function GET() {
  try {
    checkWebSessionStore();
    const probe = await fetch(backendUrl("health"), { cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (!probe.ok) throw new Error("Dependency not ready");
    return Response.json({ status: "ready" }, { headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({ status: "not_ready" }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
