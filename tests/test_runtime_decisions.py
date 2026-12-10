from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from agent.contracts.types import ExecutionStatus as State
from agent.registry.schema import PublishedAgent
from agent.runtime.decisions import (
    InvalidTransition, StepDecision, TransitionTrigger, validate_resume_step,
    validate_step_decision, validate_transition,
)


def workflow(*, version="v1", start_successors=("ask", "review")):
    return PublishedAgent.model_validate({
        "schema_version": "1", "agent_id": "frontdesk", "version": version,
        "start_step": "start", "refs": {"workflow": version},
        "steps": [
            {"step_id": "start", "type": "RULE", "successors": start_successors},
            {"step_id": "ask", "type": "WAIT_INPUT", "successors": ["done"],
             "answer_schema": {"type": "object", "properties": {"department": {"type": "string"}}}},
            {"step_id": "review", "type": "WAIT_APPROVAL", "decision_schema": "APPROVE_REJECT",
             "approval_action": "directions:review", "approval_scope": "frontdesk",
             "approval_successors": {"APPROVE": "done", "REJECT": "rejected"}},
            {"step_id": "done", "type": "FINAL"},
            {"step_id": "rejected", "type": "FINAL"},
        ],
    })


@pytest.mark.parametrize("current,trigger,target", [
    (State.PENDING, TransitionTrigger.START_JOB, State.RUNNING),
    (State.RUNNING, TransitionTrigger.STEP_DECISION, State.RUNNING),
    (State.RUNNING, TransitionTrigger.STEP_DECISION, State.WAITING_INPUT),
    (State.RUNNING, TransitionTrigger.STEP_DECISION, State.WAITING_APPROVAL),
    (State.RUNNING, TransitionTrigger.STEP_DECISION, State.RETRY_SCHEDULED),
    (State.RUNNING, TransitionTrigger.STEP_DECISION, State.COMPLETED),
    (State.RUNNING, TransitionTrigger.STEP_DECISION, State.FAILED),
    (State.WAITING_INPUT, TransitionTrigger.INPUT, State.RUNNING),
    (State.WAITING_APPROVAL, TransitionTrigger.APPROVAL, State.RUNNING),
    (State.RETRY_SCHEDULED, TransitionTrigger.RETRY_DUE, State.RUNNING),
    (State.RECONCILIATION_REQUIRED, TransitionTrigger.RECONCILIATION, State.FAILED),
])
def test_declared_state_edges(current, trigger, target):
    validate_transition(current, trigger, target)


@pytest.mark.parametrize("current,trigger,target", [
    (State.PENDING, TransitionTrigger.STEP_DECISION, State.RUNNING),
    (State.RUNNING, TransitionTrigger.INPUT, State.RUNNING),
    (State.WAITING_INPUT, TransitionTrigger.APPROVAL, State.RUNNING),
    (State.RETRY_SCHEDULED, TransitionTrigger.RETRY_DUE, State.COMPLETED),
    (State.COMPLETED, TransitionTrigger.STEP_DECISION, State.RUNNING),
    (State.FAILED, TransitionTrigger.START_JOB, State.RUNNING),
])
def test_undeclared_or_terminal_edges_are_rejected(current, trigger, target):
    with pytest.raises(InvalidTransition):
        validate_transition(current, trigger, target)


def test_handler_decisions_follow_step_type_and_pinned_edges():
    pinned = workflow()
    for step_id, decision in (
        ("start", StepDecision(next_state=State.RUNNING, next_step="ask")),
        ("ask", StepDecision(next_state=State.WAITING_INPUT)),
        ("review", StepDecision(next_state=State.WAITING_APPROVAL)),
        ("done", StepDecision(next_state=State.COMPLETED)),
        ("start", StepDecision(next_state=State.RETRY_SCHEDULED,
                               retry_due_at=datetime.now(timezone.utc))),
        ("start", StepDecision(next_state=State.FAILED)),
    ):
        validate_step_decision(pinned, State.RUNNING, step_id, decision)
    for state, step_id, decision in (
        (State.PENDING, "start", StepDecision(next_state=State.RUNNING, next_step="ask")),
        (State.RUNNING, "missing", StepDecision(next_state=State.FAILED)),
        (State.RUNNING, "start", StepDecision(next_state=State.RUNNING, next_step="done")),
        (State.RUNNING, "ask", StepDecision(next_state=State.COMPLETED)),
        (State.RUNNING, "done", StepDecision(next_state=State.RUNNING, next_step="ask")),
        (State.RUNNING, "start", StepDecision(next_state=State.RECONCILIATION_REQUIRED)),
    ):
        with pytest.raises(InvalidTransition):
            validate_step_decision(pinned, state, step_id, decision)


def test_resume_uses_pinned_waiting_branches():
    pinned = workflow()
    assert validate_resume_step(pinned, State.WAITING_INPUT, "ask") == "done"
    assert validate_resume_step(pinned, State.WAITING_APPROVAL, "review", decision="APPROVE") == "done"
    assert validate_resume_step(pinned, State.WAITING_APPROVAL, "review", decision="REJECT") == "rejected"
    for state, step_id, choice in (
        (State.WAITING_INPUT, "review", None),
        (State.WAITING_INPUT, "ask", "APPROVE"),
        (State.WAITING_APPROVAL, "review", None),
        (State.WAITING_APPROVAL, "review", "OTHER"),
        (State.RUNNING, "ask", None),
    ):
        with pytest.raises(InvalidTransition):
            validate_resume_step(pinned, state, step_id, decision=choice)


def test_resume_keeps_the_older_published_branch():
    old = workflow(version="v1")
    newer_data = workflow(version="v2").model_dump(mode="json")
    review = next(step for step in newer_data["steps"] if step["step_id"] == "review")
    review["approval_successors"] = {"APPROVE": "rejected", "REJECT": "done"}
    newer = PublishedAgent.model_validate(newer_data)
    assert validate_resume_step(old, State.WAITING_APPROVAL, "review", decision="REJECT") == "rejected"
    assert validate_resume_step(newer, State.WAITING_APPROVAL, "review", decision="REJECT") == "done"


def test_decision_shape_is_typed_and_rejects_invalid_field_combinations():
    for payload in (
        {"next_state": "RUNNING"},
        {"next_state": "COMPLETED", "next_step": "done"},
        {"next_state": "RETRY_SCHEDULED"},
        {"next_state": "RETRY_SCHEDULED", "retry_due_at": datetime.now().isoformat()},
        {"next_state": "WAITING_INPUT", "retry_due_at": datetime.now(timezone.utc)},
        {"next_state": "RUNNING", "next_step": "ask", "extra": "invalid"},
    ):
        with pytest.raises(ValidationError):
            StepDecision.model_validate(payload)
