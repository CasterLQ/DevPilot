import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { WorkspaceView } from "@/features/workspace/workspace-view";
import { useWorkspaceStore } from "@/stores/workspace-store";
import { sourceTask } from "./fixtures/proposal";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams("project=project-1&task=t1"), usePathname: () => "/workspace" }));
afterEach(() => { cleanup(); useWorkspaceStore.getState().reset(); vi.unstubAllGlobals(); });

it.each([true, false])("connects a Java report to the proposal entry only when writing is enabled: %s", async (enabled) => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["identity"], { tenant_id: "local", user_id: "alice", projects: [{ project_id: "project-1", role: "ADMIN" }],
    capabilities: { analysis: true, knowledge: true, memory: true, mcp_readonly: true, governance_backend: true, governance: enabled, github_writer: enabled } });
  useWorkspaceStore.getState().setIdentity("alice", ["project-1"], "project-1", "local");
  const task = { task_id: "t1", execution_id: "x1", project_id: "project-1", session_id: "s1", attempt_no: 1, generation: 1, lifecycle: "SUCCEEDED", outcome: "completed", task_completed: true, report_ref: { artifact_id: "r1" } };
  vi.stubGlobal("fetch", vi.fn(async (input: string) => {
    if (input.includes("/conversations?")) return Response.json({ items: [], limit: 20, offset: 0, total: 0 });
    if (input.endsWith("/report")) return Response.json({ ...sourceTask().content, task_id: "t1", execution_id: "x1", project_id: "project-1" });
    if (input.endsWith("/stream")) return new Response("", { headers: { "Content-Type": "text/event-stream" } });
    return Response.json(task);
  }));
  render(<QueryClientProvider client={client}><WorkspaceView /></QueryClientProvider>);
  await screen.findByText("Add bounded retries.");
  if (enabled) expect(await screen.findByRole("button", { name: "创建治理提案" })).toBeInTheDocument();
  else expect(screen.queryByRole("button", { name: "创建治理提案" })).not.toBeInTheDocument();
});
