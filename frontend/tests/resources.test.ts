import { afterEach, expect, it, vi } from "vitest";
import { listMemories, updateMemory } from "@/services/memories";
import { readKnowledgeFile } from "@/services/knowledge";

afterEach(() => vi.unstubAllGlobals());
it("serializes memory filters and rejects a mismatched update object", async () => {
  const fetcher = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ memories: [], total: 0, limit: 20, offset: 20 })));
  vi.stubGlobal("fetch", fetcher);
  await listMemories("project-1", { q: "%_ 中文", scope: "user", kind: "user_preference", offset: 20 });
  expect(Object.fromEntries(new URL(fetcher.mock.calls[0][0], "http://app.test").searchParams)).toEqual({ project_id: "project-1", q: "%_ 中文", scope: "user", kind: "user_preference", limit: "20", offset: "20" });
  fetcher.mockResolvedValueOnce(new Response(JSON.stringify({ id: "other", kind: "user_preference", key: "output_format", value: "JSON", scope: "user", source_type: "user_explicit", source_ref: "ref", source_quote: "quote", created_at: 1, updated_at: 1, expires_at: null, version: 1 })));
  await expect(updateMemory("project-1", "memory-1", "JSON")).rejects.toThrow();
});
it("strictly decodes MD/TXT and blocks oversized or invalid UTF-8 uploads", async () => {
  const file = (name: string, bytes: Uint8Array) => ({ name, size: bytes.length, arrayBuffer: async () => bytes.buffer }) as File;
  expect(await readKnowledgeFile(file("guide.md", new TextEncoder().encode("# 中文")))).toEqual({ filename: "guide.md", content: "# 中文" });
  await expect(readKnowledgeFile(file("guide.pdf", new Uint8Array(1)))).rejects.toThrow();
  await expect(readKnowledgeFile(file("guide.md", new Uint8Array(65537)))).rejects.toThrow();
  await expect(readKnowledgeFile(file("guide.txt", new Uint8Array([0xff])))).rejects.toThrow();
});
