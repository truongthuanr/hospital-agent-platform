"""durable execution schema

Revision ID: 0002_durable_execution
Revises: 0001_foundation
"""

from alembic import op
import sqlalchemy as sa


revision = '0002_durable_execution'
down_revision = '0001_foundation'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # PostgreSQL requires the referenced composite key before creating executions.
    op.create_unique_constraint('uq_sessions_tenant_id', 'sessions', ['tenant_id', 'id'])
    op.create_table('executions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('owner_session_id', sa.Uuid(), nullable=False),
    sa.Column('agent_id', sa.String(length=100), nullable=False),
    sa.Column('agent_version', sa.String(length=64), nullable=False),
    sa.Column('snapshot_hash', sa.String(length=64), nullable=False),
    sa.Column('workflow_ref', sa.String(length=64), nullable=False),
    sa.Column('policy_ref', sa.String(length=100), nullable=False),
    sa.Column('prompt_ref', sa.String(length=100), nullable=True),
    sa.Column('model_ref', sa.String(length=100), nullable=True),
    sa.Column('tool_contract_ref', sa.String(length=100), nullable=True),
    sa.Column('hospital_config_ref', sa.String(length=100), nullable=True),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('current_step', sa.String(length=100), nullable=True),
    sa.Column('version', sa.BigInteger(), nullable=False),
    sa.Column('trace_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('version >= 0', name='ck_executions_version_nonnegative'),
    sa.ForeignKeyConstraint(['tenant_id', 'agent_id', 'agent_version'], ['agent_versions.tenant_id', 'agent_versions.agent_id', 'agent_versions.version'], name='fk_executions_agent_version'),
    sa.ForeignKeyConstraint(['tenant_id', 'owner_session_id'], ['sessions.tenant_id', 'sessions.id'], name='fk_executions_owner_session'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'id', name='uq_executions_tenant_id')
    )
    op.create_index('ix_executions_tenant_owner_created', 'executions', ['tenant_id', 'owner_session_id', 'created_at'], unique=False)
    op.create_index('ix_executions_tenant_status_updated', 'executions', ['tenant_id', 'status', 'updated_at'], unique=False)
    op.create_table('approvals',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('execution_id', sa.Uuid(), nullable=False),
    sa.Column('execution_version', sa.BigInteger(), nullable=False),
    sa.Column('action', sa.String(length=100), nullable=False),
    sa.Column('scope', sa.String(length=100), nullable=False),
    sa.Column('decision_id', sa.Uuid(), nullable=True),
    sa.Column('decision', sa.String(length=16), nullable=True),
    sa.Column('decision_payload_hash', sa.String(length=64), nullable=True),
    sa.Column('actor_id', sa.Uuid(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('result_version', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'execution_id'], ['executions.tenant_id', 'executions.id'], name='fk_approvals_execution'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('execution_id', 'execution_version', name='uq_approvals_execution_version'),
    sa.UniqueConstraint('tenant_id', 'decision_id', name='uq_approvals_decision')
    )
    op.create_table('checkpoints',
    sa.Column('execution_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.BigInteger(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('schema_version', sa.Integer(), nullable=False),
    sa.Column('state_json', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'execution_id'], ['executions.tenant_id', 'executions.id'], name='fk_checkpoints_execution'),
    sa.PrimaryKeyConstraint('execution_id', 'version')
    )
    op.create_table('durable_jobs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('execution_id', sa.Uuid(), nullable=False),
    sa.Column('expected_version', sa.BigInteger(), nullable=False),
    sa.Column('step_id', sa.String(length=100), nullable=False),
    sa.Column('attempt_no', sa.Integer(), nullable=False),
    sa.Column('due_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('attempt_no >= 1', name='ck_durable_jobs_attempt_positive'),
    sa.CheckConstraint('expected_version >= 0', name='ck_durable_jobs_version_nonnegative'),
    sa.ForeignKeyConstraint(['tenant_id', 'execution_id'], ['executions.tenant_id', 'executions.id'], name='fk_durable_jobs_execution'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('execution_id', 'expected_version', 'step_id', 'attempt_no', name='uq_durable_jobs_identity')
    )
    op.create_index('ix_durable_jobs_ready_due', 'durable_jobs', ['due_at', 'id'], unique=False, postgresql_where=sa.text("status = 'READY'"), sqlite_where=sa.text("status = 'READY'"))
    op.create_table('execution_events',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('execution_id', sa.Uuid(), nullable=False),
    sa.Column('sequence', sa.BigInteger(), nullable=False),
    sa.Column('type', sa.String(length=80), nullable=False),
    sa.Column('payload_redacted', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['tenant_id', 'execution_id'], ['executions.tenant_id', 'executions.id'], name='fk_execution_events_execution'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('execution_id', 'sequence', name='uq_execution_events_sequence')
    )
    op.create_index('ix_execution_events_tenant_execution_sequence', 'execution_events', ['tenant_id', 'execution_id', 'sequence'], unique=False)
    op.create_table('input_requests',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('execution_id', sa.Uuid(), nullable=False),
    sa.Column('execution_version', sa.BigInteger(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_event_id', sa.Uuid(), nullable=True),
    sa.Column('consumed_payload_hash', sa.String(length=64), nullable=True),
    sa.Column('consumed_result_version', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['tenant_id', 'execution_id'], ['executions.tenant_id', 'executions.id'], name='fk_input_requests_execution'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('execution_id', 'execution_version', name='uq_input_requests_execution_version'),
    sa.UniqueConstraint('tenant_id', 'consumed_event_id', name='uq_input_requests_consumed_event')
    )
    op.create_table('step_attempts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('tenant_id', sa.Uuid(), nullable=False),
    sa.Column('execution_id', sa.Uuid(), nullable=False),
    sa.Column('step_id', sa.String(length=100), nullable=False),
    sa.Column('attempt_no', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('error_class', sa.String(length=100), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('attempt_no >= 1', name='ck_step_attempts_attempt_positive'),
    sa.ForeignKeyConstraint(['tenant_id', 'execution_id'], ['executions.tenant_id', 'executions.id'], name='fk_step_attempts_execution'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('execution_id', 'step_id', 'attempt_no', name='uq_step_attempts_identity')
    )


def downgrade() -> None:
    op.drop_table('step_attempts')
    op.drop_table('input_requests')
    op.drop_index('ix_execution_events_tenant_execution_sequence', table_name='execution_events')
    op.drop_table('execution_events')
    op.drop_index('ix_durable_jobs_ready_due', table_name='durable_jobs', postgresql_where=sa.text("status = 'READY'"), sqlite_where=sa.text("status = 'READY'"))
    op.drop_table('durable_jobs')
    op.drop_table('checkpoints')
    op.drop_table('approvals')
    op.drop_index('ix_executions_tenant_status_updated', table_name='executions')
    op.drop_index('ix_executions_tenant_owner_created', table_name='executions')
    op.drop_table('executions')
    op.drop_constraint('uq_sessions_tenant_id', 'sessions', type_='unique')
