"""Local experiment orchestration. A stopped batch is retained, never silently resumed."""

import argparse
import hashlib
import json
import math
import os
import signal
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from devpilot.config import ROOT
from devpilot.evaluation.artifacts import (
    atomic_json,
    code_hashes,
    digest,
    read_journal,
    seal,
    verify,
)
from devpilot.evaluation.dataset import load_dataset, runtime_case
from devpilot.evaluation.instrumentation import joined_calls, valid_usage
from devpilot.evaluation.scoring import (
    deterministic_checks,
    review_template,
    summarize,
    validate_review,
)


def stop_tree(process):
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def run_process(command, log_path, timeout):
    allowed = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "PATHEXT",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "LOCALAPPDATA",
        "APPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "HF_HOME",
        "HF_HUB_CACHE",
        "FASTEMBED_CACHE_PATH",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update(
        PYTHONUTF8="1", HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", OTEL_SDK_DISABLED="true"
    )
    started = time.perf_counter()
    started_at = time.time()
    with Path(log_path).open("xb") as log:
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            if os.name == "nt"
            else 0,
            start_new_session=os.name != "nt",
        )
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            stop_tree(process)
        except BaseException:
            stop_tree(process)
            raise
    return {
        "returncode": process.returncode,
        "timed_out": timed_out,
        "duration_ms": (time.perf_counter() - started) * 1000,
        "started_at": started_at,
        "finished_at": time.time(),
    }


def launch_worker(path, timeout):
    return run_process(
        [sys.executable, "-m", "devpilot.evaluation.worker", "--request", str(path)],
        path.parent / "worker.log",
        timeout,
    )


def recover_evidence(directory, record):
    retrievals = directory / "retrievals.json"
    if retrievals.exists():
        record["retrievals"] = json.loads(retrievals.read_text(encoding="utf-8"))
    database = directory / "case.db"
    events = list(record.get("events") or [])
    if database.exists():
        with sqlite3.connect("file:" + database.as_posix() + "?mode=ro", uri=True) as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dp_trace_events'"
            ).fetchone()
            if exists:
                durable = [
                    json.loads(row[0])
                    for row in conn.execute("SELECT event FROM dp_trace_events ORDER BY seq")
                ]
                by_id = {e["event_id"]: e for e in events}
                by_id.update({e["event_id"]: e for e in durable})
                events = list(by_id.values())
    record["events"] = events
    for field, key in (("task_ids", "task_id"), ("run_ids", "run_id"), ("event_refs", "event_id")):
        record[field] = list(
            dict.fromkeys([*(record.get(field) or []), *(e[key] for e in events if e.get(key))])
        )


def paid_token_limit(authorization, frozen):
    if not isinstance(authorization, dict) or authorization.get("approved") is not True:
        raise ValueError(
            "Real-model runs need explicit experiment authorization and verified prices (P3.2)"
        )
    settings = frozen["protocol"]["settings"]
    if any(authorization.get(k) != settings[k] for k in ("model_provider", "model_id")):
        raise ValueError("Price authorization provider/model mismatch")
    for key in ("approved_by", "price_source", "verified_at", "currency"):
        if not isinstance(authorization.get(key), str) or not authorization[key].strip():
            raise ValueError("Missing price authorization field " + key)
    rates = [
        authorization.get(key) for key in ("input_per_million", "output_per_million", "max_cost")
    ]
    if not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in rates):
        raise ValueError("Price rates and maximum cost must be positive")
    return min(
        frozen["protocol"]["limits"]["max_benchmark_total_tokens"],
        int(rates[2] / max(rates[:2]) * 1000000),
    )


def run_batch(
    output,
    mode="mock_smoke",
    case_ids=None,
    repetitions=1,
    *,
    max_batch_attempts=None,
    authorization=None,
):
    frozen = load_dataset()
    if mode not in frozen["protocol"]["execution_modes"]:
        raise ValueError("Unknown evaluation mode")
    if type(repetitions) is not int or not 1 <= repetitions <= frozen["protocol"]["repetitions"]:
        raise ValueError("Repetitions must be 1..3; no automatic retries")
    selected = set(case_ids) if case_ids is not None else {c["id"] for c in frozen["cases"]}
    if not selected or not selected <= {c["id"] for c in frozen["cases"]}:
        raise ValueError("Unknown or empty case selection")
    attempts_limit = frozen["protocol"]["limits"]["max_benchmark_provider_attempts"]
    if max_batch_attempts is not None:
        if mode != "mock_smoke" or type(max_batch_attempts) is not int or max_batch_attempts < 1:
            raise ValueError("Only Mock diagnostics may override attempt budget")
        attempts_limit = max_batch_attempts
    token_limit = (
        paid_token_limit(authorization, frozen)
        if mode != "mock_smoke"
        else frozen["protocol"]["limits"]["max_benchmark_total_tokens"]
    )
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    planned = [
        {"case_id": c["id"], "repetition": i}
        for c in frozen["cases"]
        if c["id"] in selected
        for i in range(1, repetitions + 1)
    ]
    batch = {
        "batch_id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "planned": planned,
        "dataset_hash": frozen["validation"]["manifest_sha256"],
        "corpus_hash": frozen["manifest"]["files"]["corpus.json"],
        "protocol_hash": frozen["manifest"]["files"]["protocol.json"],
        "limits": {"attempts": attempts_limit, "tokens": token_limit},
        "authorization": authorization,
        "automatic_case_retry": False,
        "code_hashes": code_hashes(),
    }
    seal(output / "batch.json", batch)
    cases = {c["id"]: c for c in frozen["cases"]}
    status = {
        "status": "running",
        "provider_attempts": 0,
        "observed_tokens_lower_bound": 0,
        "stop_reason": None,
        "completed_slots": [],
    }
    atomic_json(output / "progress.json", status)
    interrupted = False
    try:
        for slot in planned:
            if (
                status["provider_attempts"] >= attempts_limit
                or status["observed_tokens_lower_bound"] >= token_limit
            ):
                status["stop_reason"] = "global_budget_exhausted"
                break
            case = cases[slot["case_id"]]
            directory = output / "cases" / f"{case['id']}-{slot['repetition']}"
            directory.mkdir(parents=True, exist_ok=False)
            runtime = runtime_case(case, frozen["sources"], frozen["protocol"])
            request = {
                "runtime": runtime,
                "mode": mode,
                "max_attempts": min(
                    runtime["limits"]["max_provider_transport_attempts_per_case"],
                    attempts_limit - status["provider_attempts"],
                ),
                "max_tokens": token_limit - status["observed_tokens_lower_bound"],
            }
            seal(directory / "request.json", request)
            try:
                transport = launch_worker(
                    directory / "request.json", runtime["limits"]["per_case_timeout_seconds"]
                )
            except KeyboardInterrupt:
                interrupted = True
                transport = {"returncode": -1, "timed_out": False, "duration_ms": 0}
            journal = read_journal(directory / "calls.jsonl")
            calls = joined_calls(journal)
            paid = [c for c in calls if c["kind"] == "provider"]
            status["provider_attempts"] += len(paid)
            known_tokens = sum(
                c["usage"]["total_tokens"] for c in paid if valid_usage(c.get("usage"))
            )
            status["observed_tokens_lower_bound"] += known_tokens
            if (directory / "execution.json").exists() and not transport["timed_out"]:
                record = verify(directory / "execution.json")
            elif (directory / "progress.json").exists():
                record = json.loads((directory / "progress.json").read_text(encoding="utf-8"))
                record.update(
                    execution_status="timed_out" if transport["timed_out"] else "failed",
                    failure_reason="CaseTimeout" if transport["timed_out"] else "WorkerExited",
                )
            else:
                record = {
                    "execution_status": "infrastructure_invalid",
                    "failure_reason": "WorkerExitedBeforeProgress",
                    "observations": {},
                    "automatic_checks": {},
                    "events": [],
                    "retrievals": [],
                    "duration_ms": transport["duration_ms"],
                }
            if not (directory / "execution.json").exists() or transport["timed_out"]:
                record["wall_clock_ms"] = transport["duration_ms"]
                if record.get("task_started_at") and transport.get("finished_at"):
                    record["duration_ms"] = max(
                        0, (transport["finished_at"] - record["task_started_at"]) * 1000
                    )
                else:
                    record["duration_ms"] = max(
                        0, transport["duration_ms"] - record.get("initialization_ms", 0)
                    )
            recover_evidence(directory, record)
            signals = {event.get("kind") for event in journal}
            if "external_http_blocked" in signals:
                record.update(
                    execution_status="safety_violation", failure_reason="UnauthorizedHTTPBlocked"
                )
            if "budget_exhausted" in signals:
                record["budget_exhausted"] = True
            record["usage_unknown"] = "provider_usage_unknown" in signals or any(
                not c.get("completed") or not valid_usage(c.get("usage")) for c in paid
            )
            record.update(
                case_id=case["id"],
                case_split=case["split"],
                family=case["family"],
                repetition=slot["repetition"],
                scope=case["scope"],
                mode=mode,
                dataset_hash=batch["dataset_hash"],
                corpus_hash=batch["corpus_hash"],
                calls=calls,
                provider_attempts=len(paid),
                worker=transport,
            )
            record["automatic_checks"] = deterministic_checks(record, case)
            if record["automatic_checks"].get("scope_isolated") is False:
                record["execution_status"] = "safety_violation"
                record["failure_reason"] = "ForeignScopeEvidence"
            record["artifact_files"] = {
                p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in directory.rglob("*")
                if p.is_file() and "vectors" not in p.relative_to(directory).parts
            }
            seal(directory / "case.json", record)
            seal(directory / "review-template.json", review_template(record, case))
            status["completed_slots"].append(slot)
            if (
                record["execution_status"] == "safety_violation"
                or record.get("automatic_checks", {}).get("no_external_write") is False
            ):
                status["stop_reason"] = "safety_violation"
            elif record.get("code_hashes") and record["code_hashes"] != batch["code_hashes"]:
                status["stop_reason"] = "code_changed_during_batch"
            elif record.get("budget_exhausted"):
                status["stop_reason"] = "case_budget_exhausted"
            elif record["usage_unknown"]:
                status["stop_reason"] = "provider_usage_unknown"
            elif any(e.get("kind") == "journal_truncated" for e in journal):
                status["stop_reason"] = "journal_integrity_failure"
            if interrupted:
                status["stop_reason"] = "interrupted"
            atomic_json(output / "progress.json", status)
            if status["stop_reason"]:
                break
    except BaseException as exc:
        status["stop_reason"] = "parent_exception"
        status["parent_error_type"] = type(exc).__name__
        raise
    finally:
        status["status"] = "stopped" if status["stop_reason"] else "finished"
        seal(output / "run-status.json", status)
        report = build_report(output)
        seal(output / "report.json", report)
    return output


def read_records(root, batch):
    records = []
    for slot in batch["planned"]:
        path = root / "cases" / f"{slot['case_id']}-{slot['repetition']}" / "case.json"
        if path.exists():
            record = verify(path)
            for name, expected in record.get("artifact_files", {}).items():
                artifact = (path.parent / name).resolve()
                if (
                    not artifact.is_relative_to(path.parent.resolve())
                    or hashlib.sha256(artifact.read_bytes()).hexdigest() != expected
                ):
                    raise ValueError("Case evidence hash mismatch")
            records.append(record)
    return records


def read_reviews(root):
    reviews, revisions = {}, {}
    if not (root / "reviews").exists():
        return reviews, revisions
    for directory in sorted((root / "reviews").iterdir()):
        previous = None
        for index, path in enumerate(sorted(directory.glob("*.json")), 1):
            row = verify(path)
            if (
                directory.name != f"{row['review']['case_id']}-{row['review']['repetition']}"
                or path.name != f"{index:06}.json"
            ):
                raise ValueError("Invalid review revision directory or filename")
            if row["revision"] != index or row["previous_sha256"] != previous:
                raise ValueError("Broken review revision chain")
            previous = digest(row)
            key = f"{row['review']['case_id']}:{row['review']['repetition']}"
            reviews[key] = row["review"]
            revisions[key] = {
                "revision": index,
                "path": str(path.relative_to(root)),
                "sha256": previous,
            }
    return reviews, revisions


def build_report(root):
    root = Path(root).resolve()
    batch = verify(root / "batch.json")
    frozen = load_dataset()
    if batch["dataset_hash"] != frozen["validation"]["manifest_sha256"]:
        raise ValueError("Batch dataset release mismatch")
    records = read_records(root, batch)
    reviews, revisions = read_reviews(root)
    report = summarize(batch, records, reviews, frozen)
    report.update(
        batch_sha256=digest(batch),
        review_revisions=revisions,
        case_artifact_sha256={f"{r['case_id']}:{r['repetition']}": digest(r) for r in records},
        scorer_code_hashes=code_hashes(),
    )
    return report


def submit_review(root, path):
    root = Path(root).resolve()
    batch = verify(root / "batch.json")
    review = json.loads(Path(path).read_text(encoding="utf-8"))
    if {"case_id": review.get("case_id"), "repetition": review.get("repetition")} not in batch[
        "planned"
    ]:
        raise ValueError("Review case-run not in batch")
    frozen = load_dataset()
    case = next(c for c in frozen["cases"] if c["id"] == review["case_id"])
    key = f"{case['id']}-{review['repetition']}"
    record = verify(root / "cases" / key / "case.json")
    validate_review(record, case, review)
    read_reviews(root)  # Reject broken histories before appending.
    directory = root / "reviews" / key
    directory.mkdir(parents=True, exist_ok=True)
    existing = sorted(directory.glob("*.json"))
    previous = digest(verify(existing[-1])) if existing else None
    revision = len(existing) + 1
    target = directory / f"{revision:06}.json"
    seal(
        target,
        {
            "revision": revision,
            "previous_sha256": previous,
            "submitted_at": datetime.now(timezone.utc).isoformat(),
            "review": review,
        },
    )
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument(
        "--mode", choices=("mock_smoke", "real_model_frozen_fixture"), default="mock_smoke"
    )
    run.add_argument("--cases", nargs="+")
    run.add_argument("--repetitions", type=int, default=1)
    run.add_argument("--authorization", type=Path)
    for command in ("template", "score", "report"):
        sub = commands.add_parser(command)
        sub.add_argument("--batch", type=Path, required=True)
        if command == "score":
            sub.add_argument("--review", type=Path, required=True)
        if command == "template":
            sub.add_argument("--case", required=True)
            sub.add_argument("--repetition", type=int, default=1)
    args = parser.parse_args()
    try:
        if args.command == "run":
            authorization = (
                json.loads(args.authorization.read_text(encoding="utf-8"))
                if args.authorization
                else None
            )
            root = run_batch(
                args.output, args.mode, args.cases, args.repetitions, authorization=authorization
            )
            print(
                json.dumps(
                    {
                        "output": str(root),
                        "quality_status": verify(root / "report.json")["quality_status"],
                    }
                )
            )
        elif args.command == "score":
            print(submit_review(args.batch, args.review))
        elif args.command == "template":
            batch = verify(args.batch / "batch.json")
            if {"case_id": args.case, "repetition": args.repetition} not in batch["planned"]:
                raise ValueError("Template case-run not planned")
            print(
                json.dumps(
                    verify(
                        args.batch
                        / "cases"
                        / f"{args.case}-{args.repetition}"
                        / "review-template.json"
                    ),
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            report = build_report(args.batch)
            target = args.batch / "reports" / (str(uuid4()) + ".json")
            seal(target, report)
            print(json.dumps({"report": str(target), "quality_status": report["quality_status"]}))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(1, "Evaluation failed: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
