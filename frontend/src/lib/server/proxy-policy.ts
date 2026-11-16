const methods: Record<string, string[]> = {
  "devpilot/me": ["GET"],
  "devpilot/dashboard": ["GET"],
  "devpilot/observability/summary": ["GET"],
  "devpilot/tasks": ["GET", "POST"],
  "devpilot/sessions": ["GET"],
  "devpilot/memories": ["GET", "POST"],
  "devpilot/memories/capture": ["POST"],
  "devpilot/knowledge/documents": ["GET", "POST"],
  "devpilot/knowledge/index": ["GET"],
  "devpilot/knowledge/reindex": ["POST"],
  "devpilot/knowledge/search": ["POST"],
  "devpilot/actions": ["POST"],
  "devpilot/approvals": ["GET"],
  "devpilot/mcp/servers": ["GET"],
  "devpilot/mcp/calls": ["GET"],
  "devpilot/mcp/servers/project-readonly/tools": ["GET"],
  "devpilot/mcp/servers/project-readonly/check": ["POST"],
};

export const MAX_PROXY_BODY_BYTES = 1024 * 1024;

export function isAllowedBusinessRequest(method: string, path: string[]) {
  if (path.some((segment) => !/^[a-zA-Z0-9_-]+$/.test(segment))) return false;
  const endpoint = path.join("/");
  if (methods[endpoint]) return methods[endpoint].includes(method);
  if (/^devpilot\/sessions\/[a-zA-Z0-9_-]+$/.test(endpoint)) return method === "GET";
  if (/^devpilot\/tasks\/[a-zA-Z0-9_-]+(?:\/events)?$/.test(endpoint)) return method === "GET";
  if (/^devpilot\/tasks\/[a-zA-Z0-9_-]+\/(cancel|resume|reconcile)$/.test(endpoint)) return method === "POST";
  if (/^devpilot\/memories\/[a-zA-Z0-9_-]+$/.test(endpoint)) return ["PATCH", "DELETE"].includes(method);
  if (/^devpilot\/knowledge\/documents\/[a-zA-Z0-9_-]+$/.test(endpoint)) return method === "DELETE";
  if (/^devpilot\/knowledge\/documents\/[a-zA-Z0-9_-]+\/reindex$/.test(endpoint)) return method === "POST";
  if (/^devpilot\/(actions|approvals)\/[a-zA-Z0-9_-]+$/.test(endpoint)) return method === "GET";
  if (/^devpilot\/approvals\/[a-zA-Z0-9_-]+\/(decision|revoke)$/.test(endpoint)) return method === "POST";
  return false;
}

export async function readBoundedRequestBody(request: Request, maxBytes: number): Promise<Uint8Array | null> {
  const contentLength = Number(request.headers.get("content-length"));
  if (Number.isFinite(contentLength) && contentLength > maxBytes) return null;
  if (!request.body) return new Uint8Array();
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > maxBytes) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const body = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    body.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return body;
}

export async function readJsonBody(request: Request, maxBytes = MAX_PROXY_BODY_BYTES, allowEmpty = false): Promise<{ error: "content_type" | "too_large" | "invalid_json"; body?: never } | { error: null; body: Uint8Array }> {
  const contentType = request.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase();
  const body = await readBoundedRequestBody(request, maxBytes);
  if (!body) return { error: "too_large" };
  if (allowEmpty && body.byteLength === 0) return { error: null, body };
  if (contentType !== "application/json") return { error: "content_type" };
  try {
    JSON.parse(new TextDecoder().decode(body));
    return { error: null, body };
  } catch {
    return { error: "invalid_json" };
  }
}

export function isSafeBackendLocation(value: string, requestUrl: string, backendOrigin: string) {
  try {
    const target = new URL(value, backendOrigin);
    if (target.origin !== new URL(backendOrigin).origin) return null;
    const current = new URL(requestUrl);
    return `${target.pathname}${target.search}${target.hash}` || current.pathname;
  } catch {
    return null;
  }
}
