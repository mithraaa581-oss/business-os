"""assistant requests

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('assistant_requests',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('question', sa.Text(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('answer', sa.Text(), nullable=True),
    sa.Column('error', sa.String(length=300), nullable=True),
    sa.Column('model', sa.String(length=80), nullable=True),
    sa.Column('input_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('output_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'completed') = (answer IS NOT NULL)", name=op.f('ck_assistant_requests_answer_present')),
    sa.CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name=op.f('ck_assistant_requests_error_present')),
    sa.CheckConstraint("status IN ('running', 'completed', 'failed')", name=op.f('ck_assistant_requests_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_assistant_requests_organisation_id_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_assistant_requests_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_assistant_requests')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_assistant_requests_organisation_id_id'))
    )
    op.create_index(op.f('ix_assistant_requests_organisation_id_user_id_id'), 'assistant_requests', ['organisation_id', 'user_id', 'id'], unique=False)
    op.add_column('agent_tasks', sa.Column('request_id', sa.Integer(), nullable=True))
    op.create_index(op.f('ix_agent_tasks_organisation_id_request_id'), 'agent_tasks', ['organisation_id', 'request_id'], unique=False)
    op.create_foreign_key(op.f('fk_agent_tasks_organisation_id_request_id'), 'agent_tasks', 'assistant_requests', ['organisation_id', 'request_id'], ['organisation_id', 'id'], ondelete='CASCADE')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_agent_tasks_organisation_id_request_id'), 'agent_tasks', type_='foreignkey')
    op.drop_index(op.f('ix_agent_tasks_organisation_id_request_id'), table_name='agent_tasks')
    op.drop_column('agent_tasks', 'request_id')
    op.drop_index(op.f('ix_assistant_requests_organisation_id_user_id_id'), table_name='assistant_requests')
    op.drop_table('assistant_requests')
