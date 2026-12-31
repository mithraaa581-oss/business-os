"""approvals

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('approvals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('subject', sa.String(length=80), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('requested_by_user_id', sa.Integer(), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=False),
    sa.Column('decided_by_user_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'pending') = (decided_by_user_id IS NULL)", name=op.f('ck_approvals_human_decision')),
    sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'done')", name=op.f('ck_approvals_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'decided_by_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_approvals_organisation_id_decided_by_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id', 'requested_by_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_approvals_organisation_id_requested_by_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id', 'task_id'], ['agent_tasks.organisation_id', 'agent_tasks.id'], name=op.f('fk_approvals_organisation_id_task_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_approvals_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approvals')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_approvals_organisation_id_id'))
    )
    op.create_index(op.f('ix_approvals_organisation_id_status'), 'approvals', ['organisation_id', 'status'], unique=False)
    op.create_index('uq_approvals_open_subject', 'approvals', ['organisation_id', 'subject'], unique=True, postgresql_where=sa.text("status IN ('pending', 'approved')"))
    op.execute("INSERT INTO permissions (key, description) VALUES "
               "('approvals.decide', 'Approve or reject what agents prepare')")
    op.execute("INSERT INTO role_permissions (role_key, permission_key) VALUES "
               "('owner', 'approvals.decide'), ('manager', 'approvals.decide')")


def downgrade() -> None:
    op.execute("DELETE FROM permissions WHERE key = 'approvals.decide'")
    op.drop_index('uq_approvals_open_subject', table_name='approvals', postgresql_where=sa.text("status IN ('pending', 'approved')"))
    op.drop_index(op.f('ix_approvals_organisation_id_status'), table_name='approvals')
    op.drop_table('approvals')
