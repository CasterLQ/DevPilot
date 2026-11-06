import pytest
from test_product_api import get
from test_product_api import product as product


def test_task_filters_apply_together_before_count_and_pagination(product):
    e = product
    e.seed("first", started=100, summary="matching report")
    e.seed("second", started=150, summary="matching report")
    e.seed("end-boundary", started=200, summary="matching report")
    e.seed("failed", started=150, status="ERROR", summary="matching report")
    e.seed("publish", started=150, workflow_id="devpilot-publish-issue", summary="matching report")
    e.seed("foreign", started=150, user="bob", summary="matching report")
    e.seed("other-project", started=150, project_id="other", summary="matching report")
    params = dict(
        q="matching",
        lifecycle="completed",
        workflow_id="devpilot-analysis",
        started_from=100,
        started_before=200,
        limit=1,
    )
    page = get(e, "tasks", **params).json()
    assert page["total"] == 2 and page["items"][0]["task_id"] == "second"
    assert get(e, "tasks", offset=1, **params).json()["items"][0]["task_id"] == "first"
    assert get(e, "tasks", offset=2, **params).json()["items"] == []
    assert get(e, "tasks", q="' OR 1=1 --", lifecycle="completed").json()["total"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"lifecycle": "COMPLETED"},
        {"workflow_id": "w" * 129},
        {"started_from": -1},
        {"started_from": "nan"},
        {"started_before": "inf"},
        {"started_from": 100, "started_before": 100},
        {"started_from": 101, "started_before": 100},
    ],
)
def test_invalid_task_filters_are_rejected(product, params):
    assert get(product, "tasks", **params).status_code == 422


def test_lifecycle_filter_uses_business_task_status_instead_of_native_pause(product):
    from sqlalchemy import text

    e = product
    e.seed("waiting", status="PAUSED", workflow_id="devpilot-publish-issue")
    e.seed("finished", workflow_id="devpilot-publish-issue")
    with e.db.Session() as session:
        session.execute(
            text("UPDATE agno_runs SET run_data=json_set(run_data,'$.status','PAUSED')")
        )
        session.commit()
    waiting = get(e, "tasks", lifecycle="waiting_approval").json()
    assert [item["task_id"] for item in waiting["items"]] == ["waiting"]
    completed = get(e, "tasks", lifecycle="completed").json()
    assert [item["task_id"] for item in completed["items"]] == ["finished"]
    view = get(e, "tasks/finished").json()
    assert view["native_status"] == "PAUSED" and view["lifecycle"] == "completed"


def test_workflow_filter_uses_latest_attempt_without_duplicate_tasks(product):
    e = product
    e.seed("task")
    with e.sink.connect() as conn:
        conn.execute(
            "INSERT INTO dp_task_runs VALUES (?,?,?,?,?,?)",
            ("task", 2, "devpilot-publish-issue", "new-session", "new-run", "publish"),
        )
    assert get(e, "tasks", workflow_id="devpilot-analysis").json()["total"] == 0
    page = get(e, "tasks", workflow_id="devpilot-publish-issue").json()
    assert page["total"] == 1 and page["items"][0]["run_id"] == "new-run"


def test_filter_state_change_during_projection_requires_reload(product, monkeypatch):
    from devpilot.observability import TraceSink

    e = product
    e.seed("task")
    original = TraceSink.result

    def changed(self, scope, *args, **kwargs):
        with e.sink.connect() as conn:
            conn.execute("UPDATE dp_tasks SET status='ERROR' WHERE task_id='task'")
        return original(self, scope, *args, **kwargs)

    monkeypatch.setattr(TraceSink, "result", changed)
    assert get(e, "tasks", lifecycle="completed").status_code == 409
