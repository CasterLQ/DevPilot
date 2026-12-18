import { z } from "zod";
import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import { MAX_KNOWLEDGE_FILE_BYTES } from "@/lib/knowledge-limits";
import {
  KnowledgeIndexSchema,
  KnowledgeJobSchema,
  KnowledgePageSchema,
  KnowledgeSearchSchema,
  type KnowledgeOperation,
} from "@/types/knowledge";
const base = "/api/proxy/v1/knowledge";
export const KNOWLEDGE_UPLOAD_ACCEPT =
  ".md,.txt,.py,.java,.ts,.tsx,.js,.jsx,.go,.rs,.c,.cpp,.h,.sql,.yaml,.yml,.json";
const ALLOWED_KNOWLEDGE_EXT_RE =
  /\.(md|txt|py|java|ts|tsx|js|jsx|go|rs|c|cpp|h|sql|yaml|yml|json)$/i;

export async function readKnowledgeFile(file: File) {
  if (
    !ALLOWED_KNOWLEDGE_EXT_RE.test(file.name) ||
    /[\\/:\u0000-\u001f]/.test(file.name) ||
    file.name.startsWith(".") ||
    /^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(file.name)
  )
    throw new Error("请选择有效单层文件名的文档或代码文件（.md/.txt/.py/.java/.ts/.js/.go/.sql/.yaml/.json 等）");
  if (
    file.name.length > 128 ||
    new TextEncoder().encode(file.name).length > 240
  )
    throw new Error("文件名过长");
  if (file.size > MAX_KNOWLEDGE_FILE_BYTES) throw new Error("文件最多 3 MiB（3,145,728 字节）");
  const bytes = await file.arrayBuffer();
  if (bytes.byteLength > MAX_KNOWLEDGE_FILE_BYTES) throw new Error("文件最多 3 MiB（3,145,728 字节）");
  let content: string;
  try {
    content = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
  } catch {
    throw new Error("文件必须使用有效 UTF-8 编码");
  }
  if (!content.trim() || content.includes("\0"))
    throw new Error("文件内容为空或包含无效字符");
  return { filename: file.name, content };
}
export async function listKnowledge(
  projectId: string,
  offset: number,
  signal?: AbortSignal,
) {
  return KnowledgePageSchema.parse(
    await apiJson<unknown>(
      `${base}/documents?${new URLSearchParams({ project_id: projectId, offset: String(offset), limit: "20" })}`,
      { signal },
    ),
  );
}
export async function getKnowledgeIndex(
  projectId: string,
  signal?: AbortSignal,
) {
  return KnowledgeIndexSchema.parse(
    await apiJson<unknown>(
      `${base}/index?${new URLSearchParams({ project_id: projectId })}`,
      { signal },
    ),
  );
}
export async function getKnowledgeDocument(
  projectId: string,
  filename: string,
  signal?: AbortSignal,
) {
  const result = z
    .object({
      filename: z.string(),
      content: z.string(),
      content_hash: z.string(),
    })
    .parse(
      await apiJson<unknown>(
        `${base}/documents/${encodeURIComponent(filename)}?${new URLSearchParams({ project_id: projectId })}`,
        { signal },
      ),
    );
  if (result.filename !== filename)
    throw new ApiError(409, "返回文档与选择不一致");
  return result;
}
export async function getKnowledgeJob(
  projectId: string,
  jobId: string,
  signal?: AbortSignal,
) {
  const job = KnowledgeJobSchema.parse(
    await apiJson<unknown>(`${base}/jobs/${encodeURIComponent(jobId)}`, {
      signal,
    }),
  );
  if (job.project_id !== projectId || job.job_id !== jobId)
    throw new ApiError(409, "作业与当前项目不一致");
  return job;
}
export async function submitKnowledge(
  projectId: string,
  operation: KnowledgeOperation,
  key: string,
  signal?: AbortSignal,
) {
  const path =
    operation.action === "UPLOAD"
      ? "/documents"
      : operation.action === "DELETE"
        ? `/documents/${encodeURIComponent(operation.filename)}?${new URLSearchParams({ project_id: projectId })}`
        : "/reindex";
  const body =
    operation.action === "UPLOAD"
      ? {
          project_id: projectId,
          filename: operation.filename,
          content: operation.content,
        }
      : { project_id: projectId };
  const job = KnowledgeJobSchema.parse(
    await apiJson<unknown>(base + path, {
      method: operation.action === "DELETE" ? "DELETE" : "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: operation.action === "DELETE" ? undefined : JSON.stringify(body),
      signal,
    }),
  );
  if (job.project_id !== projectId || job.action !== operation.action)
    throw new ApiError(409, "作业与本次操作不一致");
  return job;
}
export async function searchKnowledge(
  projectId: string,
  query: string,
  signal?: AbortSignal,
) {
  return KnowledgeSearchSchema.parse(
    await apiJson<unknown>(`${base}/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, query, limit: 5 }),
      signal,
    }),
  );
}
