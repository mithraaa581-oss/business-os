"""autopilot

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('autopilots',
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('owner_user_id', sa.Integer(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('next_check_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('seen', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id', 'owner_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_autopilots_organisation_id_owner_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_autopilots_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organisation_id', name=op.f('pk_autopilots'))
    )
    op.create_table('autopilot_runs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('trigger', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('alerts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('decisions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('error', sa.String(length=300), nullable=True),
    sa.Column('model', sa.String(length=80), nullable=True),
    sa.Column('input_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('output_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'completed') = (summary IS NOT NULL)", name=op.f('ck_autopilot_runs_summary_present')),
    sa.CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name=op.f('ck_autopilot_runs_error_present')),
    sa.CheckConstraint("(status = 'running') = (finished_at IS NULL)", name=op.f('ck_autopilot_runs_finished')),
    sa.CheckConstraint("status IN ('running', 'completed', 'failed')", name=op.f('ck_autopilot_runs_status')),
    sa.CheckConstraint("trigger IN ('person', 'watch')", name=op.f('ck_autopilot_runs_trigger')),
    sa.ForeignKeyConstraint(['organisation_id', 'user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_autopilot_runs_organisation_id_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_autopilot_runs_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_autopilot_runs')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_autopilot_runs_organisation_id_id'))
    )
    op.create_index('uq_autopilot_runs_running', 'autopilot_runs', ['organisation_id'], unique=True, postgresql_where=sa.text("status = 'running'"))
    op.add_column('agent_tasks', sa.Column('autopilot_run_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_agent_tasks_organisation_id_autopilot_run_id'), 'agent_tasks', ['organisation_id', 'autopilot_run_id'], unique=False)
    op.create_foreign_key(op.f('fk_agent_tasks_organisation_id_autopilot_run_id'), 'agent_tasks', 'autopilot_runs', ['organisation_id', 'autopilot_run_id'], ['organisation_id', 'id'], ondelete='CASCADE')
    op.add_column('approvals', sa.Column('reason', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('approvals', 'reason')
    op.drop_constraint(op.f('fk_agent_tasks_organisation_id_autopilot_run_id'), 'agent_tasks', type_='foreignkey')
    op.drop_index(op.f('ix_agent_tasks_organisation_id_autopilot_run_id'), table_name='agent_tasks')
    op.drop_column('agent_tasks', 'autopilot_run_id')
    op.drop_table('autopilot_runs')
    op.drop_table('autopilots')
