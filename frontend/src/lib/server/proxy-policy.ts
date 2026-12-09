import { MAX_KNOWLEDGE_UPLOAD_BODY_BYTES } from "@/lib/knowledge-limits";

const methods: Record<string, string[]> = {
  "v1/me": ["GET"], "v1/insights": ["GET"],
  "v1/tasks": ["GET", "POST"], "v1/conversations": ["GET"],
  "v1/memory": ["GET", "POST"],
  "v1/knowledge/documents": ["GET", "POST"], "v1/knowledge/index": ["GET"],
  "v1/knowledge/reindex": ["POST"], "v1/knowledge/search": ["POST"],
  "v1/mcp/servers": ["GET"], "v1/mcp/calls": ["GET"],
  "v1/mcp/servers/project-readonly/tools": ["GET"],
  "v1/mcp/servers/project-readonly/check": ["POST"],
  "v1/governance/actions": ["GET", "POST"], "v1/governance/approvals": ["GET"],
  "v1/quota": ["GET"], "v1/ops/diagnostics": ["GET"],
};
export const MAX_PROXY_BODY_BYTES = 262144;

export function businessRequestBodyLimit(method: string, path: string[]) {
  return method === "POST" && path.join("/") === "v1/knowledge/documents"
    ? MAX_KNOWLEDGE_UPLOAD_BODY_BYTES
    : MAX_PROXY_BODY_BYTES;
}

export function isAllowedBusinessRequest(method: string, path: string[]) {
  const endpoint = path.join("/");
  if (path.length === 4 && path.slice(0, 3).join("/") === "v1/knowledge/documents") {
    const name = path[3];
    return !name.startsWith(".") && !/[\\/\u0000-\u001f]/.test(name) && /\.(md|txt)$/i.test(name)
      && name.length <= 128 && new TextEncoder().encode(name).length <= 240 && ["GET", "DELETE"].includes(method);
  }
  if (path.some((segment) => !/^[a-zA-Z0-9_-]+$/.test(segment))) return false;
  if (methods[endpoint]) return methods[endpoint].includes(method);
  if (/^v1\/conversations\/[a-zA-Z0-9_-]+$/.test(endpoint)) return method === "DELETE";
  if (/^v1\/tasks\/[a-zA-Z0-9_-]+(?:\/(report|stream))?$/.test(endpoint)) return method === "GET";
  if (/^v1\/tasks\/[a-zA-Z0-9_-]+\/cancel$/.test(endpoint)) return method === "POST";
  if (/^v1\/memory\/[a-zA-Z0-9_-]+$/.test(endpoint)) return ["PUT", "DELETE"].includes(method);
  if (/^v1\/knowledge\/jobs\/[a-zA-Z0-9_-]+$/.test(endpoint)) return method === "GET";
  if (/^v1\/governance\/actions\/[a-zA-Z0-9_-]+(?:\/audit)?$/.test(endpoint)) return method === "GET";
  if (/^v1\/governance\/actions\/[a-zA-Z0-9_-]+\/(resume|cancel|reconcile)$/.test(endpoint)) return method === "POST";
  if (/^v1\/governance\/approvals\/[a-zA-Z0-9_-]+\/(decision|revoke)$/.test(endpoint)) return method === "POST";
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
