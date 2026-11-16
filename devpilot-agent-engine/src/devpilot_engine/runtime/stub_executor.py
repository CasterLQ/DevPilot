"""Explicit offline lifecycle fixture retained from M2."""

import os
import time

from devpilot_engine.runtime.authorization import authorize


def execute_stub(repository, lease, command, fault=None):
    goal = command["payload"]["goal"]
    if "[stub:block]" in goal:
        for _ in range(30):
            time.sleep(0.2)
            if not repository.heartbeat(lease):
                return True
    outcome = "completed"
    if "[stub:insufficient]" in goal:
        outcome = "insufficient_evidence"
    elif "[stub:clarify]" in goal:
        outcome = "needs_clarification"
    elif "[stub:fail]" in goal:
        outcome = "execution_error"
    try:
        authorize(command)
    except ValueError:
        outcome = "cancelled"
    repository.finish(lease, outcome)
    if fault == "after_finish":
        os._exit(73)
    return True
