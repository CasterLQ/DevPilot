import { z } from "zod";
export const MemoryRecordSchema = z.object({
  id: z.string().min(1),
  kind: z.string(),
  key: z.string(),
  value: z.string(),
  scope: z.string(),
  source_type: z.string(),
  source_ref: z.string(),
  source_quote: z.string(),
  version: z.number().int().positive(),
  created_at: z.number(),
  updated_at: z.number(),
  expires_at: z.number().nullable(),
});
export const MemoryPageSchema = z.object({
  items: z.array(MemoryRecordSchema),
  total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100),
  offset: z.number().int().nonnegative(),
});
export type MemoryRecord = z.infer<typeof MemoryRecordSchema>;
export type MemoryFilters = { offset?: number };
export type MemoryDraft = {
  kind: "user_preference" | "project_fact";
  key: string;
  value: string;
  source_quote: string;
};
export function editableMemory(record: MemoryRecord) {
  return (
    (record.kind === "user_preference" && record.scope === "user") ||
    (record.kind === "project_fact" && record.scope === "project")
  );
}
