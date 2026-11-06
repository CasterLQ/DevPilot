import { z } from "zod";

export const KnowledgeDocumentSchema = z.object({
  id: z.string().min(1), project_id: z.string(), filename: z.string(), content_hash: z.string(),
  size_bytes: z.number().int().nonnegative(), updated_at: z.number(), status: z.string(),
});
export const KnowledgeJobSchema = z.object({
  job_id: z.string(), project_id: z.string(), actor_id: z.string(), status: z.string(), started_at: z.number(),
  finished_at: z.number().nullable(), document_count: z.number().int().nonnegative(), error_code: z.string().nullable(),
});
export const KnowledgeIndexSchema = z.object({ project_id: z.string(), index_status: z.string(), job: KnowledgeJobSchema.nullable() });
export const KnowledgePageSchema = z.object({
  documents: z.array(KnowledgeDocumentSchema), total: z.number().int().nonnegative(), limit: z.number().int().positive(),
  offset: z.number().int().nonnegative(), index_status: z.string(),
});
export const KnowledgeSearchSchema = z.object({
  project_id: z.string(), index_status: z.string(), results: z.array(z.object({
    source: z.string(), content: z.string(), score: z.number(), project_id: z.string(), content_hash: z.string(), evidence_id: z.string(), truncated: z.boolean().optional(),
  }).passthrough()),
});
export type KnowledgeDocument = z.infer<typeof KnowledgeDocumentSchema>;
export type KnowledgeSearch = z.infer<typeof KnowledgeSearchSchema>;
