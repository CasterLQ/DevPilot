import { apiJson } from "@/services/api-client";
import { DiagnosticsSchema, QuotaSummarySchema } from "@/types/m6-operations";

export async function getQuotaSummary(projectId: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId });
  return QuotaSummarySchema.parse(
    await apiJson<unknown>(`/api/proxy/v1/quota?${query}`, { signal }),
  );
}

export async function getDiagnostics(projectId: string, signal?: AbortSignal) {
  const query = new URLSearchParams({ project_id: projectId });
  return DiagnosticsSchema.parse(
    await apiJson<unknown>(`/api/proxy/v1/ops/diagnostics?${query}`, {
      signal,
    }),
  );
}
