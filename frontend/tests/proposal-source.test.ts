import { describe, expect, it } from "vitest";
import { getProposalSource } from "@/services/proposal-source";
import { sourceTask } from "./fixtures/proposal";

describe("proposal entry conditions", () => {
  it("exposes the completed GitHub report's first supported issue", () => {
    expect(getProposalSource(sourceTask(), "project-1")).toMatchObject({ repository: "test-org/demo", title: "Retry policy", evidence: ["knowledge:project-1:guide:v1"] });
  });
  it("accepts a Java SUCCEEDED analysis with a supported GitHub report", () => {
    expect(getProposalSource(sourceTask({ workflow_id: undefined, status: "SUCCEEDED", lifecycle: "SUCCEEDED" }), "project-1"))
      .toMatchObject({ repository: "test-org/demo", title: "Retry policy" });
  });
  it.each(["project", "workflow", "incomplete", "repository", "evidence", "outcome"])("withholds entry for an unsupported %s", (field) => {
    const task = sourceTask();
    if (field === "project") task.project_id = "other";
    if (field === "workflow") task.workflow_id = "devpilot-publish-issue";
    if (field === "incomplete") task.task_completed = false;
    if (field === "repository") task.content!.repository_mode = "local";
    if (field === "evidence") task.content!.evidence_catalog = {};
    if (field === "outcome") task.content!.outcome = "insufficient_evidence";
    expect(getProposalSource(task, "project-1")).toBeNull();
  });
});
