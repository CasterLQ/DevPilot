"""A persisted native approval pause with a service-only governed dispatch step."""

import time

from agno.db.sqlite import SqliteDb
from agno.workflow import Step, StepInput, StepOutput, Workflow
from agno.workflow.types import HumanReview, OnError, OnReject, OnTimeout

from devpilot.governance.contracts import ConflictError
from devpilot.governance.store import GovernanceStore, content_hash


def build_publish_workflow(settings, action_id, dispatch=None):
    store = GovernanceStore(settings.db_file)
    action = store.get_action(action_id)

    def freeze(step_input: StepInput) -> StepOutput:
        current = store.get_action(action_id)
        if content_hash(current["payload"]) != current["content_hash"]:
            raise ConflictError("Action snapshot integrity check failed")
        return StepOutput(
            content={
                "kind": "github_issue",
                "action_id": action_id,
                "action_hash": current["content_hash"],
                "task_completed": False,
            }
        )

    def protected_writer(step_input: StepInput) -> StepOutput:
        if dispatch is None:
            raise ValueError("Protected step requires a governed service worker")
        current = store.get_action(action_id)
        if content_hash(current["payload"]) != current["content_hash"]:
            raise ConflictError("Action snapshot integrity check failed")
        result = dispatch(current)
        return StepOutput(content=result, stop=result.get("operation_state") != "succeeded")

    return Workflow(
        id="devpilot-publish-issue",
        db=SqliteDb(db_file=str(settings.db_file)),
        telemetry=False,
        steps=[
            Step(
                name="FreezeAction",
                executor=freeze,
                human_review=HumanReview(on_error=OnError.fail),
            ),
            Step(
                name="ExecuteApprovedIssue",
                executor=protected_writer,
                human_review=HumanReview(
                    requires_confirmation=True,
                    on_reject=OnReject.cancel,
                    on_error=OnError.fail,
                    timeout=max(0, int(action["expires_at"] - time.time())),
                    on_timeout=OnTimeout.cancel,
                ),
            ),
        ],
    )
