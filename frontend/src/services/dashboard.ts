import { DashboardSchema, type InsightWindow } from "@/types/insights";
import { readInsight } from "./insights";

export type { InsightWindow };
export function getDashboard(projectId: string, window: InsightWindow, signal?: AbortSignal) {
  return readInsight("dashboard", DashboardSchema, projectId, window, signal);
}
