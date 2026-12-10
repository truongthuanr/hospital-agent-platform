"""Validate proposed transitions before a runtime transaction begins.

The caller must supply the exact published snapshot pinned by the execution.
These checks do not replace the version and job checks in commit_decision.
"""

from enum import StrEnum
from types import MappingProxyType
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, model_validator

from agent.contracts.types import ExecutionStatus
from agent.registry.schema import PublishedAgent, StepType


class TransitionTrigger(StrEnum):
    START_JOB = "START_JOB"
    STEP_DECISION = "STEP_DECISION"
    INPUT = "INPUT"
    APPROVAL = "APPROVAL"
    RETRY_DUE = "RETRY_DUE"
    RECONCILIATION = "RECONCILIATION"


# Explicit state machine. A trigger is part of the edge: a waiting state cannot
# be resumed by a worker's ordinary step decision, for example.
TRANSITIONS = MappingProxyType({
    (ExecutionStatus.PENDING, TransitionTrigger.START_JOB): frozenset({ExecutionStatus.RUNNING}),
    (ExecutionStatus.RUNNING, TransitionTrigger.STEP_DECISION): frozenset({
        ExecutionStatus.RUNNING, ExecutionStatus.WAITING_INPUT,
        ExecutionStatus.WAITING_APPROVAL, ExecutionStatus.RETRY_SCHEDULED,
        ExecutionStatus.RECONCILIATION_REQUIRED, ExecutionStatus.COMPLETED,
        ExecutionStatus.FAILED,
    }),
    (ExecutionStatus.WAITING_INPUT, TransitionTrigger.INPUT): frozenset({ExecutionStatus.RUNNING}),
    (ExecutionStatus.WAITING_APPROVAL, TransitionTrigger.APPROVAL): frozenset({ExecutionStatus.RUNNING}),
    (ExecutionStatus.RETRY_SCHEDULED, TransitionTrigger.RETRY_DUE): frozenset({ExecutionStatus.RUNNING}),
    (ExecutionStatus.RECONCILIATION_REQUIRED, TransitionTrigger.RECONCILIATION): frozenset({
        ExecutionStatus.RUNNING, ExecutionStatus.FAILED,
    }),
})


class InvalidTransition(ValueError):
    """The proposed state, trigger, or graph edge is not permitted."""


class StepDecision(BaseModel):
    """A deterministic step handler's proposed outcome, never a database command."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    next_state: ExecutionStatus
    next_step: str | None = Field(default=None, min_length=1)
    checkpoint_delta: dict[str, JsonValue] = Field(default_factory=dict)
    output_ref: str | None = Field(default=None, min_length=1)
    retry_due_at: AwareDatetime | None = None
    operation_id: UUID | None = None

    @model_validator(mode="after")
    def valid_shape(self) -> "StepDecision":
        if self.next_state == ExecutionStatus.RUNNING:
            if self.next_step is None:
                raise ValueError("RUNNING decision requires a next step")
        elif self.next_step is not None:
            raise ValueError("Only a RUNNING decision selects a next step")
        if (self.retry_due_at is not None) != (self.next_state == ExecutionStatus.RETRY_SCHEDULED):
            raise ValueError("Retry due time is required only for RETRY_SCHEDULED")
        if self.operation_id is not None and self.next_state != ExecutionStatus.RECONCILIATION_REQUIRED:
            raise ValueError("Operation ID is only valid for reconciliation")
        return self


def validate_transition(current: ExecutionStatus, trigger: TransitionTrigger, target: ExecutionStatus) -> None:
    """Check an execution-state edge, including the event that caused it."""
    if target not in TRANSITIONS.get((current, trigger), frozenset()):
        raise InvalidTransition(f"{current} cannot reach {target} through {trigger}")


def _step(pinned: PublishedAgent, step_id: str):
    step = next((item for item in pinned.steps if item.step_id == step_id), None)
    if step is None:
        raise InvalidTransition(f"Step {step_id!r} is absent from the pinned workflow")
    return step


def validate_step_decision(
    pinned: PublishedAgent, current_state: ExecutionStatus, current_step: str, decision: StepDecision,
) -> None:
    """Check a handler result against the pinned graph and current execution state."""
    validate_transition(current_state, TransitionTrigger.STEP_DECISION, decision.next_state)
    step = _step(pinned, current_step)
    expected = {
        StepType.RULE: ExecutionStatus.RUNNING,
        StepType.WAIT_INPUT: ExecutionStatus.WAITING_INPUT,
        StepType.WAIT_APPROVAL: ExecutionStatus.WAITING_APPROVAL,
        StepType.FINAL: ExecutionStatus.COMPLETED,
    }[step.type]
    if decision.next_state not in (expected, ExecutionStatus.RETRY_SCHEDULED, ExecutionStatus.FAILED):
        # Reconciliation is reserved for future effectful step types.
        raise InvalidTransition(f"{step.type} cannot produce {decision.next_state}")
    if decision.next_state == ExecutionStatus.RUNNING and decision.next_step not in step.successors:
        raise InvalidTransition(f"{decision.next_step!r} is not a successor of {current_step!r}")


def validate_resume_step(
    pinned: PublishedAgent, current_state: ExecutionStatus, current_step: str,
    *, decision: str | None = None,
) -> str:
    """Return the pinned successor for an authorized input or approval submission.

    Actor, request ID, token, schema, and version checks belong to the future
    submission transaction; this function checks only state and graph edges.
    """
    if current_state == ExecutionStatus.WAITING_INPUT:
        validate_transition(current_state, TransitionTrigger.INPUT, ExecutionStatus.RUNNING)
        step = _step(pinned, current_step)
        if step.type != StepType.WAIT_INPUT or decision is not None:
            raise InvalidTransition("Input resume requires a WAIT_INPUT step without a decision")
        return step.successors[0]
    if current_state == ExecutionStatus.WAITING_APPROVAL:
        validate_transition(current_state, TransitionTrigger.APPROVAL, ExecutionStatus.RUNNING)
        step = _step(pinned, current_step)
        if step.type != StepType.WAIT_APPROVAL or decision not in ("APPROVE", "REJECT"):
            raise InvalidTransition("Approval resume requires APPROVE or REJECT on WAIT_APPROVAL")
        assert step.approval_successors is not None  # PublishedAgent validates this contract.
        return getattr(step.approval_successors, decision)
    raise InvalidTransition(f"{current_state} is not a waiting state")
