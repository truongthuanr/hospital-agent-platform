"""Schema invariants needed before admission and worker transactions exist."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import create_engine, event, insert
from sqlalchemy.exc import IntegrityError

from agent.db import Base
from agent.identity.models import AuthSession, Tenant
from agent.registry.models import AgentVersion
from agent.runtime.models import (
    Approval, Checkpoint, DurableJob, Execution, ExecutionEvent, InputRequest, StepAttempt,
)


def test_durable_uniqueness_and_tenant_paths():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    t1, t2, s1, s2, execution_id = (uuid4() for _ in range(5))

    with engine.connect() as connection:
        transaction = connection.begin()

        def add(model, **values):
            connection.execute(insert(model).values(**values))

        def rejects(model, **values):
            try:
                with connection.begin_nested():
                    add(model, **values)
            except IntegrityError:
                return
            raise AssertionError(f"{model.__tablename__} accepted invalid row")

        try:
            for tenant in (t1, t2):
                add(Tenant, id=tenant, name=str(tenant))
            for tenant, session_id in ((t1, s1), (t2, s2)):
                add(AuthSession, id=session_id, tenant_id=tenant, actor_id=uuid4(),
                    actor_type="patient", roles=["patient"], token_hash=uuid4().hex,
                    expires_at=now, created_at=now)
            add(AgentVersion, tenant_id=t1, agent_id="demo", version="1", snapshot={},
                snapshot_hash="a" * 64, published_at=now)
            execution = dict(id=execution_id, tenant_id=t1, owner_session_id=s1,
                             agent_id="demo", agent_version="1", snapshot_hash="a" * 64,
                             workflow_ref="1", policy_ref="foundation-v1", status="PENDING",
                             current_step="start", version=0, trace_id=uuid4(),
                             created_at=now, updated_at=now)
            add(Execution, **execution)
            rejects(Execution, **{**execution, "id": uuid4(), "version": -1})
            rejects(Execution, **{**execution, "id": uuid4(), "owner_session_id": s2})
            rejects(Execution, **{**execution, "id": uuid4(), "tenant_id": t2,
                                  "owner_session_id": s2})

            checkpoint = dict(execution_id=execution_id, version=0, tenant_id=t1,
                              schema_version=1, state_json={"workflow_step": "start"}, created_at=now)
            add(Checkpoint, **checkpoint)
            rejects(Checkpoint, **checkpoint)
            rejects(Checkpoint, **{**checkpoint, "version": 1, "tenant_id": t2})

            event_row = dict(id=uuid4(), tenant_id=t1, execution_id=execution_id,
                             sequence=0, type="CREATED", payload_redacted={}, created_at=now)
            add(ExecutionEvent, **event_row)
            rejects(ExecutionEvent, **{**event_row, "id": uuid4()})
            rejects(ExecutionEvent, **{**event_row, "id": uuid4(), "tenant_id": t2, "sequence": 1})

            attempt = dict(id=uuid4(), tenant_id=t1, execution_id=execution_id,
                           step_id="start", attempt_no=1, status="RUNNING", started_at=now)
            add(StepAttempt, **attempt)
            rejects(StepAttempt, **{**attempt, "id": uuid4()})
            rejects(StepAttempt, **{**attempt, "id": uuid4(), "tenant_id": t2, "attempt_no": 2})

            request = dict(id=uuid4(), tenant_id=t1, execution_id=execution_id,
                           execution_version=1, kind="INPUT", token_hash="b" * 64,
                           expires_at=now, created_at=now)
            add(InputRequest, **request)
            rejects(InputRequest, **{**request, "id": uuid4()})
            rejects(InputRequest, **{**request, "id": uuid4(), "tenant_id": t2, "execution_version": 2})

            approval = dict(id=uuid4(), tenant_id=t1, execution_id=execution_id,
                            execution_version=2, action="approve", scope="demo",
                            decision_id=uuid4(), created_at=now)
            add(Approval, **approval)
            rejects(Approval, **{**approval, "id": uuid4(), "execution_version": 3})
            rejects(Approval, **{**approval, "id": uuid4(), "tenant_id": t2, "execution_version": 3, "decision_id": uuid4()})

            job = dict(id=uuid4(), tenant_id=t1, execution_id=execution_id,
                       expected_version=0, step_id="start", attempt_no=1,
                       due_at=now, status="READY", created_at=now)
            add(DurableJob, **job)
            rejects(DurableJob, **{**job, "id": uuid4()})
            rejects(DurableJob, **{**job, "id": uuid4(), "tenant_id": t2, "attempt_no": 2})
        finally:
            transaction.rollback()
    engine.dispose()
