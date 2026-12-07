import { z } from "zod";
const page = {
  total: z.number().int().nonnegative(),
  limit: z.number().int().min(1).max(100),
  offset: z.number().int().nonnegative(),
};
export const KnowledgeDocumentSchema = z.object({
  filename: z.string(),
  content_hash: z.string(),
  size_bytes: z.number().int().nonnegative(),
});
export const KnowledgeJobSummarySchema = z.object({
  job_id: z.string(),
  action: z.enum(["UPLOAD", "DELETE", "REINDEX"]),
  status: z.enum(["PENDING", "RUNNING", "SUCCEEDED", "FAILED"]),
  error_code: z.string().nullable(),
});
export const KnowledgeJobSchema = KnowledgeJobSummarySchema.extend({
  project_id: z.string(),
  base_version: z.number().int(),
  target_version: z.number().int(),
});
export const KnowledgeIndexSchema = z.object({
  config_version: z.number().int(),
  knowledge_version: z.string(),
  blocked: z.boolean(),
  jobs: z.array(KnowledgeJobSummarySchema),
});
export const KnowledgePageSchema = z.object({
  documents: z.array(KnowledgeDocumentSchema),
  ...page,
});
export const KnowledgeSearchSchema = z.object({
  items: z.array(
    z
      .object({
        source: z.string(),
        content: z.string(),
        score: z.number(),
        content_hash: z.string(),
        evidence_id: z.string(),
        project_id: z.string(),
        lexical_score: z.number().optional(),
        retrieval_method: z.string().optional(),
      })
      .passthrough(),
  ),
});
export type KnowledgeDocument = z.infer<typeof KnowledgeDocumentSchema>;
export type KnowledgeSearch = z.infer<typeof KnowledgeSearchSchema>;
export type KnowledgeJob = z.infer<typeof KnowledgeJobSchema>;
export type KnowledgeOperation =
  | { action: "UPLOAD"; filename: string; content: string }
  | { action: "DELETE"; filename: string }
  | { action: "REINDEX" };
