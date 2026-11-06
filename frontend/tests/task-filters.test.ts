import { expect, it } from "vitest";
import { parseTaskLocation, taskFiltersFromDraft, taskListUrl } from "@/services/task-filters";

it("round-trips combined filters, Unix zero and the selected task in the URL", () => {
  const filters = { q: "%_ 中文", lifecycle: "completed" as const, workflow_id: "devpilot-analysis", started_from: 0, started_before: 100.5, offset: 20, limit: 20 };
  const url = taskListUrl("project-1", filters, "task-1");
  const state = parseTaskLocation(new URL(url, "http://app.test").searchParams);
  expect(state).toMatchObject({ taskId: "task-1", filters, error: null });
  expect(taskFiltersFromDraft(state.draft)).toMatchObject({ filters: { ...filters, offset: 0 }, error: null });
});

it("blocks invalid dates, reversed ranges and malformed URL values before a request", () => {
  const draft = { q: "", lifecycle: "", workflow_id: "", from: "2026-11-06T12:00", before: "2026-11-06T11:00" };
  expect(taskFiltersFromDraft(draft).error).toBeTruthy();
  expect(taskFiltersFromDraft({ ...draft, from: "bad" }).error).toBeTruthy();
  for (const query of ["offset=-1", "started_from=Infinity", "started_from=2&started_before=1", "lifecycle=future", "task=bad%2Fid"]) {
    expect(parseTaskLocation(new URLSearchParams(query)).error).toBeTruthy();
  }
});
