from enum import StrEnum

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StepType(StrEnum):
    RULE = "RULE"
    WAIT_INPUT = "WAIT_INPUT"
    WAIT_APPROVAL = "WAIT_APPROVAL"
    FINAL = "FINAL"


class AnswerField(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal["string", "integer", "number", "boolean"]
    enum: tuple[str, ...] | None = None
    min_length: int | None = Field(default=None, ge=0)
    max_length: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def valid_constraints(self) -> "AnswerField":
        if self.type != "string" and (self.enum is not None or self.min_length is not None or self.max_length is not None):
            raise ValueError("Only string fields support enum and length constraints")
        if self.enum is not None and (not self.enum or len(set(self.enum)) != len(self.enum)):
            raise ValueError("String enum must contain distinct values")
        if self.min_length is not None and self.max_length is not None and self.min_length > self.max_length:
            raise ValueError("Minimum length exceeds maximum length")
        if self.enum is not None and any(
            (self.min_length is not None and len(item) < self.min_length)
            or (self.max_length is not None and len(item) > self.max_length) for item in self.enum
        ):
            raise ValueError("Enum value violates length constraints")
        return self


class AnswerSchema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal["object"]
    properties: dict[str, AnswerField] = Field(min_length=1)
    required: tuple[str, ...] = ()
    additional_properties: Literal[False] = False

    @model_validator(mode="after")
    def valid_required(self) -> "AnswerSchema":
        if any(not name for name in self.properties):
            raise ValueError("Answer field names cannot be empty")
        if len(set(self.required)) != len(self.required) or not set(self.required) <= self.properties.keys():
            raise ValueError("Required answer fields must be distinct declared properties")
        return self


class ApprovalSuccessors(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    APPROVE: str = Field(min_length=1)
    REJECT: str = Field(min_length=1)


class StepDefinition(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    step_id: str = Field(min_length=1, max_length=100)
    type: StepType
    input_schema_version: str = "1"
    output_schema_version: str = "1"
    successors: tuple[str, ...] = ()
    answer_schema: AnswerSchema | None = None
    decision_schema: Literal["APPROVE_REJECT"] | None = None
    approval_action: str | None = Field(default=None, min_length=1)
    approval_scope: str | None = Field(default=None, min_length=1)
    approval_successors: ApprovalSuccessors | None = None
    timeout_seconds: int = Field(default=20, ge=1, le=300)
    max_attempts: int = Field(default=3, ge=1, le=10)

    @model_validator(mode="after")
    def valid_step_contract(self) -> "StepDefinition":
        approval_fields = (self.decision_schema, self.approval_action, self.approval_scope, self.approval_successors)
        if self.type == StepType.WAIT_INPUT:
            if self.answer_schema is None or len(self.successors) != 1 or any(x is not None for x in approval_fields):
                raise ValueError("WAIT_INPUT requires an answer schema and exactly one successor")
        elif self.type == StepType.WAIT_APPROVAL:
            if (self.answer_schema is not None or self.successors or self.decision_schema != "APPROVE_REJECT"
                    or self.approval_action is None or self.approval_scope is None or self.approval_successors is None):
                raise ValueError("WAIT_APPROVAL requires action, scope, decision schema and both branches")
        elif self.answer_schema is not None or any(x is not None for x in approval_fields):
            raise ValueError("Waiting contracts are only valid on waiting steps")
        if self.type == StepType.FINAL and self.successors:
            raise ValueError("FINAL cannot have successors")
        if self.type == StepType.RULE and (not self.successors or len(set(self.successors)) != len(self.successors)):
            raise ValueError("RULE requires distinct successors")
        return self

    def next_steps(self) -> tuple[str, ...]:
        if self.approval_successors is not None:
            return (self.approval_successors.APPROVE, self.approval_successors.REJECT)
        return self.successors


class VersionReferences(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    workflow: str
    policy: str = "foundation-v1"
    prompt: str | None = None
    model: str | None = None
    tool_contract: str | None = None
    hospital_config: str | None = None


class PublishedAgent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1"]
    agent_id: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1, max_length=64)
    start_step: str
    steps: tuple[StepDefinition, ...]
    refs: VersionReferences

    @model_validator(mode="after")
    def valid_graph(self) -> "PublishedAgent":
        if self.refs.workflow != self.version or self.refs.policy != "foundation-v1":
            raise ValueError("Invalid version references")
        by_id = {step.step_id: step for step in self.steps}
        if len(by_id) != len(self.steps) or self.start_step not in by_id:
            raise ValueError("Duplicate step IDs or missing start step")
        for step in self.steps:
            if any(next_id not in by_id for next_id in step.next_steps()):
                raise ValueError("Missing successor")
            if any(step.output_schema_version != by_id[next_id].input_schema_version for next_id in step.next_steps()):
                raise ValueError("Incompatible step contracts")
        visited: set[str] = set()
        active: set[str] = set()

        def visit(step_id: str) -> None:
            if step_id in active:
                raise ValueError("Unbounded workflow loop")
            if step_id in visited:
                return
            active.add(step_id)
            for successor in by_id[step_id].next_steps():
                visit(successor)
            active.remove(step_id)
            visited.add(step_id)

        visit(self.start_step)
        if len(visited) != len(by_id) or any(not by_id[x].next_steps() and by_id[x].type != StepType.FINAL for x in visited):
            raise ValueError("Unreachable steps or non-terminal dead end")
        return self
