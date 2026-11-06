import { z } from "zod";

export const MemoryRecordSchema = z.object({
  id: z.string().min(1), kind: z.enum(["user_preference", "project_fact"]), key: z.string(), value: z.string(),
  scope: z.enum(["user", "project"]), source_type: z.string(), source_ref: z.string(), source_quote: z.string(),
  version: z.number().int().positive(), created_at: z.number(), updated_at: z.number(), expires_at: z.number().nullable(),
});
export const MemoryPageSchema = z.object({
  memories: z.array(MemoryRecordSchema), total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100), offset: z.number().int().nonnegative(),
});
export type MemoryRecord = z.infer<typeof MemoryRecordSchema>;
export type MemoryFilters = { q?: string; scope?: "user" | "project"; kind?: "user_preference" | "project_fact"; offset?: number };
