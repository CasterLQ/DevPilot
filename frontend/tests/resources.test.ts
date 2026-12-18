import { afterEach, expect, it, vi } from "vitest";
import { apiJson } from "@/services/api-client";
import { updateMemory, deleteMemory } from "@/services/memories";
import {
  readKnowledgeFile,
  searchKnowledge,
  submitKnowledge,
} from "@/services/knowledge";
import { MemoryRecordSchema, editableMemory } from "@/types/memory";
import { KnowledgeIndexSchema } from "@/types/knowledge";
import { McpCallPageSchema, McpCheckSchema } from "@/types/mcp";
import { BasicInsightsSchema } from "@/features/insights/basic-insights";
vi.mock("@/services/api-client", () => ({ apiJson: vi.fn() }));
afterEach(() => vi.resetAllMocks());
const record = {
  id: "m1",
  kind: "project_fact",
  key: "runtime",
  value: "old",
  scope: "project",
  source_type: "user_explicit",
  source_ref: "r1",
  source_quote: "quote",
  version: 2,
  created_at: 1,
  updated_at: 1,
  expires_at: null,
};

it("sends explicit memory identity, expected version and a stable request id for update and delete", async () => {
  vi.mocked(apiJson)
    .mockResolvedValueOnce({ ...record, value: "new", version: 3 })
    .mockResolvedValueOnce({ deleted: true, memory_id: "m1", version: 4 });
  await updateMemory("p1", record, "new", "update-1");
  expect(
    JSON.parse(String(vi.mocked(apiJson).mock.calls[0][1]?.body)),
  ).toMatchObject({
    project_id: "p1",
    request_id: "update-1",
    expected_version: 2,
    kind: "project_fact",
    key: "runtime",
    scope: "project",
    value: "new",
  });
  expect(vi.mocked(apiJson).mock.calls[0][1]?.method).toBe("PUT");
  await deleteMemory("p1", { ...record, version: 3 }, "delete-1");
  expect(JSON.parse(String(vi.mocked(apiJson).mock.calls[1][1]?.body))).toEqual(
    { project_id: "p1", request_id: "delete-1", expected_version: 3 },
  );
  expect(
    editableMemory(
      MemoryRecordSchema.parse({ ...record, kind: "task_episode" }),
    ),
  ).toBe(false);
});
it("submits versioned resource jobs and accepts internal retrieval scope hashes", async () => {
  vi.mocked(apiJson).mockResolvedValueOnce({
    job_id: "j1",
    project_id: "p1",
    action: "UPLOAD",
    status: "PENDING",
    base_version: 1,
    target_version: 2,
    error_code: null,
  });
  const job = await submitKnowledge(
    "p1",
    { action: "UPLOAD", filename: "guide.md", content: "text" },
    "same-key",
  );
  expect(job.status).toBe("PENDING");
  expect(
    new Headers(vi.mocked(apiJson).mock.calls[0][1]?.headers).get(
      "Idempotency-Key",
    ),
  ).toBe("same-key");
  vi.mocked(apiJson).mockResolvedValueOnce({
    items: [
      {
        source: "guide.md",
        content: "text",
        score: 1,
        project_id: "internal-scope-hash",
        content_hash: "h",
        evidence_id: "e",
      },
    ],
  });
  expect((await searchKnowledge("p1", "text")).items[0].project_id).toBe(
    "internal-scope-hash",
  );
  expect(
    KnowledgeIndexSchema.parse({
      config_version: 2,
      knowledge_version: "v2",
      blocked: true,
      jobs: [
        {
          job_id: "j1",
          action: "DELETE",
          status: "FAILED",
          error_code: "BUILD_FAILED",
        },
      ],
    }).blocked,
  ).toBe(true);
});
it("strictly reads UTF-8 documents and rejects invalid, reserved or oversized files", async () => {
  const file = (name: string, bytes: Uint8Array) =>
    ({
      name,
      size: bytes.length,
      arrayBuffer: async () => bytes.buffer,
    }) as File;
  expect(
    await readKnowledgeFile(
      file("中文.md", new TextEncoder().encode("# 中文")),
    ),
  ).toEqual({ filename: "中文.md", content: "# 中文" });
  for (const name of ["worker.py", "Service.java", "adapter.ts", "schema.sql", "config.yaml", "manifest.json"])
    expect(
      await readKnowledgeFile(file(name, new TextEncoder().encode("ok"))),
    ).toEqual({ filename: name, content: "ok" });
  for (const name of ["../guide.md", "CON.txt", ".hidden.md", "guide.pdf", "malware.exe"])
    await expect(
      readKnowledgeFile(file(name, new Uint8Array([65]))),
    ).rejects.toThrow();
  await expect(
    readKnowledgeFile(file("guide.md", new Uint8Array(3145729))),
  ).rejects.toThrow();
  await expect(
    readKnowledgeFile(file("guide.txt", new Uint8Array([0xff]))),
  ).rejects.toThrow();
});
it("accepts a three-MiB UTF-8 document and rejects bytes above the limit", async () => {
  const bytes = new TextEncoder().encode("中".repeat(1048576));
  const file = { name: "large.md", size: bytes.length, arrayBuffer: async () => bytes.buffer } as File;
  const result = await readKnowledgeFile(file);
  expect(new TextEncoder().encode(result.content).byteLength).toBe(3145728);
  await expect(readKnowledgeFile({ ...file, size: 3145729 } as File)).rejects.toThrow();
});
it("preserves the original UTF-8 BOM and CRLF bytes when reading a document", async () => {
  const original = new TextEncoder().encode('\uFEFF# 中文\r\n"quoted" \\ path\r\n');
  const file = { name: "original.md", size: original.byteLength, arrayBuffer: async () => original.buffer } as File;
  const result = await readKnowledgeFile(file);
  expect([...new TextEncoder().encode(result.content)]).toEqual([...original]);
});
it("keeps HTTP-successful MCP failure states and actual terminal tool names", () => {
  expect(
    McpCheckSchema.parse({
      server_id: "project-readonly",
      status: "timeout",
      checked_at: 1,
      duration_ms: 10000,
      tool_count: 0,
      error_code: "TIMEOUT",
      tools: [],
    }).status,
  ).toBe("timeout");
  const page = McpCallPageSchema.parse({
    items: [
      {
        event_id: "e",
        execution_id: "x",
        task_id: "t",
        stage: "Knowledge",
        tool: "search_project_knowledge",
        status: "succeeded",
        duration_ms: 10,
        timestamp: 1,
        server_id: "project-readonly",
        attribution: "recorded_mcp",
        arguments: "private",
      },
    ],
    total: 1,
    offset: 0,
    limit: 20,
    coverage: "m4_terminal_events",
  });
  expect(page.items[0].tool).toBe("search_project_knowledge");
  expect(page.items[0]).not.toHaveProperty("arguments");
});
it("preserves uncollected usage as null and a reported zero as zero", () => {
  const summary = {
    totals: { tasks: 0, completed: 0, failed: 0 },
    duration_basis: "task_wall_time_including_queue",
    duration: { measured_tasks: 0, average_task_wall_ms: null },
    usage: {
      reported_requests: 0,
      missing_requests: 1,
      input_tokens: null,
      output_tokens: null,
      status: "unavailable",
    },
  };
  expect(BasicInsightsSchema.parse(summary).usage.input_tokens).toBeNull();
  expect(
    BasicInsightsSchema.parse({
      ...summary,
      usage: {
        ...summary.usage,
        reported_requests: 1,
        status: "reported",
        input_tokens: 0,
        output_tokens: 0,
      },
    }).usage.input_tokens,
  ).toBe(0);
});
