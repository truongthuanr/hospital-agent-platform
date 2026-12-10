from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from agent.db import Base
from agent.identity.models import Tenant
from agent.registry.schema import PublishedAgent
from agent.registry.service import load, publish


def workflow(steps, *, version="waiting-1"):
    return {"schema_version": "1", "agent_id": "frontdesk", "version": version,
            "start_step": "start", "steps": steps, "refs": {"workflow": version}}


def answer_schema():
    return {"type": "object", "properties": {"department": {"type": "string", "enum": ["A", "B"]}},
            "required": ["department"]}


def waiting_steps():
    return [
        {"step_id": "start", "type": "RULE", "successors": ["ask", "review"]},
        {"step_id": "ask", "type": "WAIT_INPUT", "answer_schema": answer_schema(), "successors": ["done"]},
        {"step_id": "review", "type": "WAIT_APPROVAL", "decision_schema": "APPROVE_REJECT",
         "approval_action": "directions:review", "approval_scope": "frontdesk",
         "approval_successors": {"APPROVE": "done", "REJECT": "rejected"}},
        {"step_id": "done", "type": "FINAL"},
        {"step_id": "rejected", "type": "FINAL"},
    ]


def test_waiting_workflow_publishes_and_loads_without_changing_prior_snapshot():
    engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    tenant_id = uuid4()
    prior = PublishedAgent.model_validate(workflow([
        {"step_id": "start", "type": "RULE", "successors": ["done"]},
        {"step_id": "done", "type": "FINAL"}], version="foundation-1"))
    waiting = PublishedAgent.model_validate(workflow(waiting_steps()))
    with Session(engine) as db:
        db.add(Tenant(id=tenant_id, name="Synthetic Hospital"))
        db.commit()
        publish(db, tenant_id, prior)
        publish(db, tenant_id, waiting)
        assert load(db, tenant_id, "frontdesk", "foundation-1") == prior
        assert load(db, tenant_id, "frontdesk", "waiting-1") == waiting
    engine.dispose()


@pytest.mark.parametrize("change", [
    lambda s: s[1].pop("answer_schema"),
    lambda s: s[1].update(successors=[]),
    lambda s: s[1].update(successors=["done", "rejected"]),
    lambda s: s[1].update(answer_schema={"type": "object", "properties": {"x": {"type": "integer", "enum": ["A"]}}}),
    lambda s: s[1].update(answer_schema={"type": "object", "properties": {"x": {"type": "string"}}, "required": ["missing"]}),
    lambda s: s[2].pop("approval_successors"),
    lambda s: s[2].update(approval_successors={"APPROVE": "done"}),
    lambda s: s[2].update(approval_successors={"APPROVE": "done", "REJECT": "missing"}),
    lambda s: s[2].update(decision_schema="OTHER"),
    lambda s: s[1].update(successors=["ask"]),
    lambda s: s[1].update(output_schema_version="2"),
])
def test_invalid_waiting_contract_or_graph_is_rejected(change):
    steps = waiting_steps()
    change(steps)
    with pytest.raises(ValidationError):
        PublishedAgent.model_validate(workflow(steps))
