"""the address someone says they will email from

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'email_senders',
        sa.Column('address', sa.String(length=254), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_email_senders_user_id'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('address', name=op.f('pk_email_senders')),
    )
    op.create_index(op.f('ix_email_senders_user_id'), 'email_senders', ['user_id'])


def downgrade() -> None:
    op.drop_table('email_senders')
