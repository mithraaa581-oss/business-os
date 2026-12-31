"""workflows

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('workflows',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('owner_user_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('schedule', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id', 'owner_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_workflows_organisation_id_owner_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_workflows_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflows')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_workflows_organisation_id_id'))
    )
    op.create_index('ix_workflows_due', 'workflows', ['next_run_at'], unique=False, postgresql_where=sa.text('is_active'))
    op.create_table('workflow_runs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('workflow_id', sa.Integer(), nullable=False),
    sa.Column('trigger', sa.String(length=20), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'running') = (finished_at IS NULL)", name=op.f('ck_workflow_runs_finished')),
    sa.CheckConstraint("status IN ('running', 'completed', 'partial', 'failed')", name=op.f('ck_workflow_runs_status')),
    sa.CheckConstraint("trigger IN ('person', 'schedule')", name=op.f('ck_workflow_runs_trigger')),
    sa.ForeignKeyConstraint(['organisation_id', 'workflow_id'], ['workflows.organisation_id', 'workflows.id'], name=op.f('fk_workflow_runs_organisation_id_workflow_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_workflow_runs_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workflow_runs'))
    )
    op.create_index(op.f('ix_workflow_runs_organisation_id_workflow_id_id'), 'workflow_runs', ['organisation_id', 'workflow_id', 'id'], unique=False)
    op.create_index('uq_workflow_runs_running', 'workflow_runs', ['workflow_id'], unique=True, postgresql_where=sa.text("status = 'running'"))


def downgrade() -> None:
    op.drop_table('workflow_runs')
    op.drop_table('workflows')
