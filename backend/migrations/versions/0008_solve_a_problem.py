"""problems put to BIZIQ, with its plan and what it sent for approval

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('assistant_requests', sa.Column('solve', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('assistant_requests', sa.Column('plan', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column('assistant_requests', sa.Column('actions', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column('assistant_requests', 'actions')
    op.drop_column('assistant_requests', 'plan')
    op.drop_column('assistant_requests', 'solve')
