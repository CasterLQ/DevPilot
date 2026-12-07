import { expect, it } from "vitest";
import { isAllowedBusinessRequest } from "@/lib/server/proxy-policy";
it("allows the explicit Java product routes including encoded filename consumers", () => {
  expect(isAllowedBusinessRequest("DELETE", ["v1", "conversations", "session-one"])).toBe(true);
  expect(isAllowedBusinessRequest("POST", ["v1", "conversations", "session-one"])).toBe(false);
  for (const [method, path] of [["GET", "v1/me"], ["GET", "v1/tasks/t1/stream"], ["GET", "v1/knowledge/documents/项目指南.md"], ["PUT", "v1/memory/m1"], ["POST", "v1/governance/actions/a1/reconcile"], ["GET", "v1/quota"], ["GET", "v1/ops/diagnostics"]]) expect(isAllowedBusinessRequest(method, path.split("/"))).toBe(true);
  for (const path of ["devpilot/me", "v1/auth/session", "internal/v1/quota/reserve", "v1/knowledge/documents/../secret.md", "v1/knowledge/documents/.hidden.md"]) expect(isAllowedBusinessRequest("GET", path.split("/"))).toBe(false);
});
