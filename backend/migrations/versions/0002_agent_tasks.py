"""agent tasks

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

PERMISSIONS = {
    "agents.run": ("Give tasks to agents", ["owner", "manager", "staff"]),
    "hr.view": ("See employee, attendance and hiring records", ["owner", "manager"]),
    "records.import": ("Import business records from files", ["owner", "manager"]),
}


def upgrade() -> None:
    op.create_table('agent_tasks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('parent_id', sa.Integer(), nullable=True),
    sa.Column('requested_by_user_id', sa.Integer(), nullable=False),
    sa.Column('requested_by_agent', sa.String(length=40), nullable=True),
    sa.Column('agent_key', sa.String(length=40), nullable=False),
    sa.Column('capability', sa.String(length=60), nullable=False),
    sa.Column('inputs', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('priority', sa.String(length=10), server_default='normal', nullable=False),
    sa.Column('status', sa.String(length=20), server_default='pending', nullable=False),
    sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('result', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.String(length=300), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'completed') = (result IS NOT NULL)", name=op.f('ck_agent_tasks_result_present')),
    sa.CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name=op.f('ck_agent_tasks_error_present')),
    sa.CheckConstraint("priority IN ('low', 'normal', 'high')", name=op.f('ck_agent_tasks_priority')),
    sa.CheckConstraint("status IN ('pending', 'running', 'waiting_approval', 'completed', 'failed', 'cancelled')", name=op.f('ck_agent_tasks_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'parent_id'], ['agent_tasks.organisation_id', 'agent_tasks.id'], name=op.f('fk_agent_tasks_organisation_id_parent_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id', 'requested_by_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_agent_tasks_organisation_id_requested_by_user_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_agent_tasks_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_agent_tasks')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_agent_tasks_organisation_id_id'))
    )
    op.create_index(op.f('ix_agent_tasks_organisation_id_agent_key_id'), 'agent_tasks', ['organisation_id', 'agent_key', 'id'], unique=False)
    op.create_index(op.f('ix_agent_tasks_organisation_id_parent_id'), 'agent_tasks', ['organisation_id', 'parent_id'], unique=False)
    op.create_table('agent_task_dependencies',
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('task_id', sa.Integer(), nullable=False),
    sa.Column('depends_on_id', sa.Integer(), nullable=False),
    sa.CheckConstraint('task_id <> depends_on_id', name=op.f('ck_agent_task_dependencies_not_itself')),
    sa.ForeignKeyConstraint(['organisation_id', 'depends_on_id'], ['agent_tasks.organisation_id', 'agent_tasks.id'], name=op.f('fk_agent_task_dependencies_organisation_id_depends_on_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id', 'task_id'], ['agent_tasks.organisation_id', 'agent_tasks.id'], name=op.f('fk_agent_task_dependencies_organisation_id_task_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_agent_task_dependencies_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('task_id', 'depends_on_id', name=op.f('pk_agent_task_dependencies'))
    )
    permissions = sa.table("permissions", sa.column("key"), sa.column("description"))
    grants = sa.table("role_permissions", sa.column("role_key"), sa.column("permission_key"))
    op.bulk_insert(permissions, [
        {"key": key, "description": description} for key, (description, _) in PERMISSIONS.items()
    ])
    op.bulk_insert(grants, [
        {"role_key": role, "permission_key": key}
        for key, (_, roles) in PERMISSIONS.items() for role in roles
    ])


def downgrade() -> None:
    keys = ", ".join(f"'{key}'" for key in PERMISSIONS)
    op.execute(f"DELETE FROM permissions WHERE key IN ({keys})")
    op.drop_table('agent_task_dependencies')
    op.drop_index(op.f('ix_agent_tasks_organisation_id_parent_id'), table_name='agent_tasks')
    op.drop_index(op.f('ix_agent_tasks_organisation_id_agent_key_id'), table_name='agent_tasks')
    op.drop_table('agent_tasks')
