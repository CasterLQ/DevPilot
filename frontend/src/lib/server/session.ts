export const SESSION_COOKIE = process.env.CONTROL_SESSION_COOKIE ?? "SESSION";

export function backendUrl(path: string) {
  const base = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:38080";
  return new URL(path, base.endsWith("/") ? base : `${base}/`);
}

export function isSameOriginRequest(request: Request) {
  try {
    if (!process.env.APP_ORIGIN && process.env.NODE_ENV === "production") return false;
    return request.headers.get("origin") === new URL(process.env.APP_ORIGIN ?? request.url).origin;
  } catch { return false; }
}

export function sessionCookieHeader(request: Request) {
  return (request.headers.get("cookie") ?? "").split(";").map((part) => part.trim())
    .find((part) => part.startsWith(`${SESSION_COOKIE}=`)) ?? "";
}

export function expireSession(headers: Headers) {
  const secure = process.env.APP_ORIGIN?.startsWith("https://") ? "; Secure" : "";
  headers.append("Set-Cookie", `${SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict${secure}`);
}

// Java owns the session. Scope its cookie to the public frontend host and paths.
export function forwardSessionCookies(upstream: Response, headers: Headers) {
  for (const cookie of upstream.headers.getSetCookie()) {
    const [pair, ...attributes] = cookie.split(";").map((part) => part.trim());
    if (!pair.startsWith(`${SESSION_COOKIE}=`)) continue;
    const retained = attributes.filter((attribute) => !/^(domain|path|httponly|samesite|secure)(=|$)/i.test(attribute));
    const secure = attributes.some((attribute) => /^secure$/i.test(attribute)) || process.env.APP_ORIGIN?.startsWith("https://");
    headers.append("Set-Cookie", [pair, ...retained, "Path=/", "HttpOnly", "SameSite=Strict", ...(secure ? ["Secure"] : [])].join("; "));
  }
}

export function upstreamHeaders(request: Request) {
  const headers = new Headers({ Accept: request.headers.get("accept") ?? "application/json" });
  const cookie = sessionCookieHeader(request);
  if (cookie) headers.set("Cookie", cookie);
  return headers;
}

export function publicUpstreamLocation(value: string) {
  const target = new URL(value, backendUrl("/"));
  if (target.origin !== backendUrl("/").origin || !target.pathname.startsWith("/api/v1/")) return null;
  return `/api/proxy${target.pathname.slice(4)}${target.search}`;
}
