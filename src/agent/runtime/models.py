"""Durable execution rows. Payload columns contain references or redacted data only."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKeyConstraint, Index, Integer,
    JSON, String, UniqueConstraint, Uuid, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from agent.db import Base


class Execution(Base):
    __tablename__ = "executions"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "owner_session_id"], ["sessions.tenant_id", "sessions.id"], name="fk_executions_owner_session"),
        ForeignKeyConstraint(["tenant_id", "agent_id", "agent_version"], ["agent_versions.tenant_id", "agent_versions.agent_id", "agent_versions.version"], name="fk_executions_agent_version"),
        UniqueConstraint("tenant_id", "id", name="uq_executions_tenant_id"),
        CheckConstraint("version >= 0", name="ck_executions_version_nonnegative"),
        Index("ix_executions_tenant_owner_created", "tenant_id", "owner_session_id", "created_at"),
        Index("ix_executions_tenant_status_updated", "tenant_id", "status", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    owner_session_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    agent_id: Mapped[str] = mapped_column(String(100), nullable=False)
    agent_version: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    workflow_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    prompt_ref: Mapped[str | None] = mapped_column(String(100))
    model_ref: Mapped[str | None] = mapped_column(String(100))
    tool_contract_ref: Mapped[str | None] = mapped_column(String(100))
    hospital_config_ref: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    current_step: Mapped[str | None] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    trace_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Checkpoint(Base):
    __tablename__ = "checkpoints"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "execution_id"], ["executions.tenant_id", "executions.id"], name="fk_checkpoints_execution"),
    )

    execution_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    version: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False)
    state_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ExecutionEvent(Base):
    __tablename__ = "execution_events"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "execution_id"], ["executions.tenant_id", "executions.id"], name="fk_execution_events_execution"),
        UniqueConstraint("execution_id", "sequence", name="uq_execution_events_sequence"),
        Index("ix_execution_events_tenant_execution_sequence", "tenant_id", "execution_id", "sequence"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    sequence: Mapped[int] = mapped_column(BigInteger, nullable=False)
    type: Mapped[str] = mapped_column(String(80), nullable=False)
    payload_redacted: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StepAttempt(Base):
    __tablename__ = "step_attempts"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "execution_id"], ["executions.tenant_id", "executions.id"], name="fk_step_attempts_execution"),
        UniqueConstraint("execution_id", "step_id", "attempt_no", name="uq_step_attempts_identity"),
        CheckConstraint("attempt_no >= 1", name="ck_step_attempts_attempt_positive"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    step_id: Mapped[str] = mapped_column(String(100), nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_class: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InputRequest(Base):
    __tablename__ = "input_requests"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "execution_id"], ["executions.tenant_id", "executions.id"], name="fk_input_requests_execution"),
        UniqueConstraint("execution_id", "execution_version", name="uq_input_requests_execution_version"),
        UniqueConstraint("tenant_id", "consumed_event_id", name="uq_input_requests_consumed_event"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    consumed_payload_hash: Mapped[str | None] = mapped_column(String(64))
    consumed_result_version: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "execution_id"], ["executions.tenant_id", "executions.id"], name="fk_approvals_execution"),
        UniqueConstraint("execution_id", "execution_version", name="uq_approvals_execution_version"),
        UniqueConstraint("tenant_id", "decision_id", name="uq_approvals_decision"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    scope: Mapped[str] = mapped_column(String(100), nullable=False)
    decision_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    decision: Mapped[str | None] = mapped_column(String(16))
    decision_payload_hash: Mapped[str | None] = mapped_column(String(64))
    actor_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_version: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DurableJob(Base):
    __tablename__ = "durable_jobs"
    __table_args__ = (
        ForeignKeyConstraint(["tenant_id", "execution_id"], ["executions.tenant_id", "executions.id"], name="fk_durable_jobs_execution"),
        UniqueConstraint("execution_id", "expected_version", "step_id", "attempt_no", name="uq_durable_jobs_identity"),
        CheckConstraint("expected_version >= 0", name="ck_durable_jobs_version_nonnegative"),
        CheckConstraint("attempt_no >= 1", name="ck_durable_jobs_attempt_positive"),
        Index("ix_durable_jobs_ready_due", "due_at", "id", postgresql_where=text("status = 'READY'"), sqlite_where=text("status = 'READY'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    execution_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    expected_version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    step_id: Mapped[str] = mapped_column(String(100), nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
