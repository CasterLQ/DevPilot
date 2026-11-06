import { z } from "zod";
import { apiJson } from "./api-client";
import { ApiError } from "@/types/api";
import { KnowledgeDocumentSchema, KnowledgeIndexSchema, KnowledgeJobSchema, KnowledgePageSchema, KnowledgeSearchSchema } from "@/types/knowledge";

const base = "/api/proxy/devpilot/knowledge";
function checkProject(actual: string, expected: string) {
  if (actual !== expected) throw new ApiError(409, "知识项目作用域不一致，请重新读取");
}
export async function readKnowledgeFile(file: File) {
  if (!/\.(md|txt)$/i.test(file.name) || /[\\/:]/.test(file.name) || file.name.startsWith(".")) throw new Error("请选择单层文件名的 MD 或 TXT 文件");
  if (file.size > 65536) throw new Error("文件最多 64 KiB");
  const bytes = await file.arrayBuffer();
  if (bytes.byteLength > 65536) throw new Error("文件最多 64 KiB");
  let content: string;
  try { content = new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
  catch { throw new Error("文件必须使用有效 UTF-8 编码"); }
  if (!content.trim()) throw new Error("文件内容不能为空");
  return { filename: file.name, content };
}
export async function listKnowledge(projectId: string, q: string, offset: number, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId, q, offset: String(offset), limit: "20" });
  const page = KnowledgePageSchema.parse(await apiJson<unknown>(`${base}/documents?${query}`, { signal }));
  for (const document of page.documents) checkProject(document.project_id, projectId);
  return page;
}
export async function getKnowledgeIndex(projectId: string, signal?: AbortSignal) {
  const state = KnowledgeIndexSchema.parse(await apiJson<unknown>(`${base}/index?${new URLSearchParams({ project_id: projectId })}`, { signal }));
  checkProject(state.project_id, projectId);
  if (state.job) checkProject(state.job.project_id, projectId);
  return state;
}
export async function uploadKnowledge(projectId: string, file: { filename: string; content: string }, signal?: AbortSignal) {
  const document = KnowledgeDocumentSchema.parse(await apiJson<unknown>(`${base}/documents`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId, ...file }), signal,
  }));
  checkProject(document.project_id, projectId);
  return document;
}
export async function reindexKnowledge(projectId: string, signal?: AbortSignal) {
  const result = z.object({ index_status: z.string(), job: KnowledgeJobSchema }).parse(await apiJson<unknown>(`${base}/reindex`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId }), signal,
  }));
  checkProject(result.job.project_id, projectId);
  return result;
}
export async function deleteKnowledge(projectId: string, id: string, signal?: AbortSignal) {
  const result = z.object({ deleted: z.literal(true), document_id: z.string(), index_status: z.string() }).parse(await apiJson<unknown>(`${base}/documents/${encodeURIComponent(id)}?${new URLSearchParams({ project_id: projectId })}`, { method: "DELETE", signal }));
  if (result.document_id !== id) throw new ApiError(409, "知识文档已变化，请重新读取");
  return result;
}
export async function searchKnowledge(projectId: string, query: string, signal?: AbortSignal) {
  const result = KnowledgeSearchSchema.parse(await apiJson<unknown>(`${base}/search`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId, query, limit: 5 }), signal,
  }));
  checkProject(result.project_id, projectId);
  for (const item of result.results) checkProject(item.project_id, projectId);
  return result;
}
