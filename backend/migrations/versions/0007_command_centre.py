"""follow-up questions, reviewed warnings, collaborations and a chained audit log

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('assistant_requests', sa.Column('follows_id', sa.Integer(), nullable=True))
    op.create_foreign_key(op.f('fk_assistant_requests_organisation_id_follows_id'), 'assistant_requests', 'assistant_requests', ['organisation_id', 'follows_id'], ['organisation_id', 'id'], ondelete='CASCADE')
    op.create_table('alert_reviews',
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('alert_id', sa.String(length=80), nullable=False),
    sa.Column('severity', sa.String(length=10), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("severity IN ('critical', 'warning', 'info')", name=op.f('ck_alert_reviews_severity')),
    sa.ForeignKeyConstraint(['organisation_id', 'user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_alert_reviews_organisation_id_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_alert_reviews_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('organisation_id', 'alert_id', name=op.f('pk_alert_reviews'))
    )
    op.create_table('collaborations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('playbook', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(status = 'running') = (finished_at IS NULL)", name=op.f('ck_collaborations_finished')),
    sa.CheckConstraint("status IN ('running', 'completed', 'partial', 'failed')", name=op.f('ck_collaborations_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_collaborations_organisation_id_user_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_collaborations_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_collaborations'))
    )
    op.create_index(op.f('ix_collaborations_organisation_id_id'), 'collaborations', ['organisation_id', 'id'], unique=False)
    op.create_index('uq_collaborations_running', 'collaborations', ['organisation_id', 'user_id'], unique=True, postgresql_where=sa.text("status = 'running'"))
    chain_audit_log()


def chain_audit_log() -> None:
    """Each entry's hash covers the one before it, so a changed or missing entry breaks the chain."""
    op.add_column('audit_logs', sa.Column('entry_hash', sa.String(length=64), nullable=True))
    op.execute("""
        CREATE FUNCTION audit_entry_hash(previous text, entry audit_logs) RETURNS text
        LANGUAGE sql STABLE AS $$
            SELECT encode(sha256(convert_to(jsonb_build_array(
                previous, entry.id, entry.organisation_id, entry.actor_type, entry.actor_name,
                entry.action, entry.summary, entry.details, extract(epoch FROM entry.created_at)
            )::text, 'UTF8')), 'hex')
        $$
    """)
    # The one time existing entries are touched: to add their hash. Nothing else in them changes.
    op.execute("ALTER TABLE audit_logs DISABLE TRIGGER audit_logs_append_only")
    op.execute("""
        DO $$
        DECLARE entry audit_logs; previous text; org integer;
        BEGIN
            FOR entry IN SELECT * FROM audit_logs ORDER BY organisation_id, id LOOP
                IF org IS DISTINCT FROM entry.organisation_id THEN
                    previous := NULL; org := entry.organisation_id;
                END IF;
                previous := audit_entry_hash(previous, entry);
                UPDATE audit_logs SET entry_hash = previous WHERE id = entry.id;
            END LOOP;
        END $$
    """)
    op.execute("ALTER TABLE audit_logs ENABLE TRIGGER audit_logs_append_only")
    op.alter_column('audit_logs', 'entry_hash', nullable=False)
    op.execute("""
        CREATE FUNCTION audit_logs_chain() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE previous text;
        BEGIN
            -- One writer at a time per organisation, so ids and hashes are in the same order.
            PERFORM pg_advisory_xact_lock(7007, NEW.organisation_id);
            NEW.id := nextval(pg_get_serial_sequence('audit_logs', 'id'));
            SELECT entry_hash INTO previous FROM audit_logs
            WHERE organisation_id = NEW.organisation_id ORDER BY id DESC LIMIT 1;
            NEW.entry_hash := audit_entry_hash(previous, NEW);
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER audit_logs_chain BEFORE INSERT ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_chain()
    """)
    op.execute("""
        CREATE TRIGGER audit_logs_no_truncate BEFORE TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_append_only()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_logs_no_truncate ON audit_logs")
    op.execute("DROP TRIGGER audit_logs_chain ON audit_logs")
    op.execute("DROP FUNCTION audit_logs_chain()")
    op.execute("DROP FUNCTION audit_entry_hash(text, audit_logs)")
    op.drop_column('audit_logs', 'entry_hash')
    op.drop_table('collaborations')
    op.drop_table('alert_reviews')
    op.drop_constraint(op.f('fk_assistant_requests_organisation_id_follows_id'), 'assistant_requests', type_='foreignkey')
    op.drop_column('assistant_requests', 'follows_id')
