import { ApiError } from "@/types/api";

export function mcpErrorMessage(error: unknown) {
  return error instanceof ApiError ? error.message : "MCP数据暂时无法读取，请重试";
}

export function mcpTime(seconds: number) {
  return new Date(seconds * 1000).toLocaleString("zh-CN");
}
