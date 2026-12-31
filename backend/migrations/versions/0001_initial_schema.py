"""initial schema

Revision ID: 0001
Revises: 
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('organisations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('is_demo', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_organisations'))
    )
    op.create_table('permissions',
    sa.Column('key', sa.String(length=60), nullable=False),
    sa.Column('description', sa.String(length=200), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_permissions'))
    )
    op.create_table('roles',
    sa.Column('key', sa.String(length=40), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.PrimaryKeyConstraint('key', name=op.f('pk_roles'))
    )
    op.create_table('audit_logs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('actor_type', sa.String(length=20), nullable=False),
    sa.Column('actor_name', sa.String(length=120), nullable=False),
    sa.Column('action', sa.String(length=80), nullable=False),
    sa.Column('summary', sa.String(length=300), nullable=False),
    sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_audit_logs_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_logs'))
    )
    op.create_index(op.f('ix_audit_logs_organisation_id_id'), 'audit_logs', ['organisation_id', 'id'], unique=False)
    op.create_table('business_documents',
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('category', sa.String(length=60), nullable=False),
    sa.Column('storage_key', sa.String(length=300), nullable=True),
    sa.Column('media_type', sa.String(length=100), nullable=True),
    sa.Column('document_date', sa.Date(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_business_documents_origin')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_business_documents_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_documents')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_business_documents_organisation_id_id'))
    )
    op.create_table('compliance_requirements',
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('source', sa.String(length=300), nullable=False),
    sa.Column('due_on', sa.Date(), nullable=False),
    sa.Column('needs_document', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('completed_on', sa.Date(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_compliance_requirements_origin')),
    sa.CheckConstraint('length(trim(source)) > 0', name=op.f('ck_compliance_requirements_source_present')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_compliance_requirements_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_compliance_requirements')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_compliance_requirements_organisation_id_id'))
    )
    op.create_index(op.f('ix_compliance_requirements_organisation_id_due_on'), 'compliance_requirements', ['organisation_id', 'due_on'], unique=False)
    op.create_table('customers',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('segment', sa.String(length=60), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_customers_origin')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_customers_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_customers')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_customers_organisation_id_id'))
    )
    op.create_table('employees',
    sa.Column('employee_code', sa.String(length=40), nullable=False),
    sa.Column('full_name', sa.String(length=120), nullable=False),
    sa.Column('job_title', sa.String(length=120), nullable=False),
    sa.Column('department', sa.String(length=60), nullable=False),
    sa.Column('started_on', sa.Date(), nullable=False),
    sa.Column('ended_on', sa.Date(), nullable=True),
    sa.Column('monthly_salary', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_employees_origin')),
    sa.CheckConstraint('monthly_salary >= 0', name=op.f('ck_employees_salary')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_employees_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_employees')),
    sa.UniqueConstraint('organisation_id', 'employee_code', name=op.f('uq_employees_organisation_id_employee_code')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_employees_organisation_id_id'))
    )
    op.create_table('expenses',
    sa.Column('description', sa.String(length=200), nullable=False),
    sa.Column('category', sa.String(length=60), nullable=False),
    sa.Column('department', sa.String(length=60), nullable=True),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('incurred_on', sa.Date(), nullable=False),
    sa.Column('is_recurring', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_expenses_origin')),
    sa.CheckConstraint('amount > 0', name=op.f('ck_expenses_amount_positive')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_expenses_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_expenses')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_expenses_organisation_id_id'))
    )
    op.create_index(op.f('ix_expenses_organisation_id_incurred_on'), 'expenses', ['organisation_id', 'incurred_on'], unique=False)
    op.create_table('job_openings',
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('department', sa.String(length=60), nullable=False),
    sa.Column('criteria', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_job_openings_origin')),
    sa.CheckConstraint("status IN ('open', 'closed')", name=op.f('ck_job_openings_status')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_job_openings_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job_openings')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_job_openings_organisation_id_id'))
    )
    op.create_table('marketing_campaigns',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('channel', sa.String(length=60), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('ends_on', sa.Date(), nullable=True),
    sa.Column('spend', sa.Numeric(precision=14, scale=2), server_default='0', nullable=False),
    sa.Column('impressions', sa.Integer(), server_default='0', nullable=False),
    sa.Column('clicks', sa.Integer(), server_default='0', nullable=False),
    sa.Column('leads_generated', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_marketing_campaigns_origin')),
    sa.CheckConstraint('clicks <= impressions', name=op.f('ck_marketing_campaigns_clicks_within_impressions')),
    sa.CheckConstraint('spend >= 0 AND impressions >= 0 AND clicks >= 0', name=op.f('ck_marketing_campaigns_metrics')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_marketing_campaigns_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_marketing_campaigns')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_marketing_campaigns_organisation_id_id'))
    )
    op.create_table('role_permissions',
    sa.Column('role_key', sa.String(length=40), nullable=False),
    sa.Column('permission_key', sa.String(length=60), nullable=False),
    sa.ForeignKeyConstraint(['permission_key'], ['permissions.key'], name=op.f('fk_role_permissions_permission_key'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['role_key'], ['roles.key'], name=op.f('fk_role_permissions_role_key'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('role_key', 'permission_key', name=op.f('pk_role_permissions'))
    )
    op.create_table('suppliers',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=True),
    sa.Column('phone', sa.String(length=40), nullable=True),
    sa.Column('lead_time_days', sa.Integer(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_suppliers_origin')),
    sa.CheckConstraint('lead_time_days >= 0', name=op.f('ck_suppliers_lead_time')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_suppliers_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_suppliers')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_suppliers_organisation_id_id'))
    )
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('full_name', sa.String(length=120), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('role_key', sa.String(length=40), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('email = lower(email)', name=op.f('ck_users_email_lowercase')),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_users_organisation_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['role_key'], ['roles.key'], name=op.f('fk_users_role_key')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_users_organisation_id_id'))
    )
    op.create_table('attendance',
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('work_date', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('checked_in', sa.Time(), nullable=True),
    sa.Column('checked_out', sa.Time(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_attendance_origin')),
    sa.CheckConstraint("status IN ('present', 'absent', 'leave')", name=op.f('ck_attendance_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'employee_id'], ['employees.organisation_id', 'employees.id'], name=op.f('fk_attendance_organisation_id_employee_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_attendance_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_attendance')),
    sa.UniqueConstraint('organisation_id', 'employee_id', 'work_date', name=op.f('uq_attendance_organisation_id_employee_id_work_date')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_attendance_organisation_id_id'))
    )
    op.create_table('compliance_documents',
    sa.Column('requirement_id', sa.Integer(), nullable=False),
    sa.Column('document_id', sa.Integer(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_compliance_documents_origin')),
    sa.ForeignKeyConstraint(['organisation_id', 'document_id'], ['business_documents.organisation_id', 'business_documents.id'], name=op.f('fk_compliance_documents_organisation_id_document_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'requirement_id'], ['compliance_requirements.organisation_id', 'compliance_requirements.id'], name=op.f('fk_compliance_documents_organisation_id_requirement_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_compliance_documents_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_compliance_documents')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_compliance_documents_organisation_id_id')),
    sa.UniqueConstraint('organisation_id', 'requirement_id', 'document_id', name=op.f('uq_compliance_documents_organisation_id_requirement_id_document_id'))
    )
    op.create_table('inventory_items',
    sa.Column('sku', sa.String(length=60), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('supplier_id', sa.Integer(), nullable=True),
    sa.Column('unit_cost', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('reorder_point', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('reorder_quantity', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_inventory_items_origin')),
    sa.CheckConstraint('reorder_point >= 0', name=op.f('ck_inventory_items_reorder_point')),
    sa.CheckConstraint('reorder_quantity > 0', name=op.f('ck_inventory_items_reorder_quantity')),
    sa.CheckConstraint('unit_cost >= 0 AND unit_price >= 0', name=op.f('ck_inventory_items_prices')),
    sa.ForeignKeyConstraint(['organisation_id', 'supplier_id'], ['suppliers.organisation_id', 'suppliers.id'], name=op.f('fk_inventory_items_organisation_id_supplier_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_inventory_items_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_inventory_items')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_inventory_items_organisation_id_id')),
    sa.UniqueConstraint('organisation_id', 'sku', name=op.f('uq_inventory_items_organisation_id_sku'))
    )
    op.create_table('job_applications',
    sa.Column('job_opening_id', sa.Integer(), nullable=False),
    sa.Column('candidate_name', sa.String(length=120), nullable=False),
    sa.Column('candidate_email', sa.String(length=254), nullable=True),
    sa.Column('resume_document_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('decided_by_user_id', sa.Integer(), nullable=True),
    sa.Column('applied_on', sa.Date(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_job_applications_origin')),
    sa.CheckConstraint("status IN ('received', 'in_review', 'interview', 'hired', 'declined')", name=op.f('ck_job_applications_status')),
    sa.CheckConstraint("status NOT IN ('hired', 'declined') OR decided_by_user_id IS NOT NULL", name=op.f('ck_job_applications_human_decision')),
    sa.ForeignKeyConstraint(['organisation_id', 'decided_by_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_job_applications_organisation_id_decided_by_user_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'job_opening_id'], ['job_openings.organisation_id', 'job_openings.id'], name=op.f('fk_job_applications_organisation_id_job_opening_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'resume_document_id'], ['business_documents.organisation_id', 'business_documents.id'], name=op.f('fk_job_applications_organisation_id_resume_document_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_job_applications_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job_applications')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_job_applications_organisation_id_id'))
    )
    op.create_index(op.f('ix_job_applications_organisation_id_job_opening_id'), 'job_applications', ['organisation_id', 'job_opening_id'], unique=False)
    op.create_table('leave_requests',
    sa.Column('employee_id', sa.Integer(), nullable=False),
    sa.Column('leave_type', sa.String(length=40), nullable=False),
    sa.Column('starts_on', sa.Date(), nullable=False),
    sa.Column('ends_on', sa.Date(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('decided_by_user_id', sa.Integer(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_leave_requests_origin')),
    sa.CheckConstraint("status IN ('pending', 'approved', 'declined', 'cancelled')", name=op.f('ck_leave_requests_status')),
    sa.CheckConstraint("status NOT IN ('approved', 'declined') OR decided_by_user_id IS NOT NULL", name=op.f('ck_leave_requests_human_decision')),
    sa.CheckConstraint('ends_on >= starts_on', name=op.f('ck_leave_requests_dates')),
    sa.ForeignKeyConstraint(['organisation_id', 'decided_by_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_leave_requests_organisation_id_decided_by_user_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'employee_id'], ['employees.organisation_id', 'employees.id'], name=op.f('fk_leave_requests_organisation_id_employee_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_leave_requests_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_leave_requests')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_leave_requests_organisation_id_id'))
    )
    op.create_index(op.f('ix_leave_requests_organisation_id_status'), 'leave_requests', ['organisation_id', 'status'], unique=False)
    op.create_table('purchase_orders',
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('supplier_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('ordered_on', sa.Date(), nullable=True),
    sa.Column('expected_on', sa.Date(), nullable=True),
    sa.Column('received_on', sa.Date(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_purchase_orders_origin')),
    sa.CheckConstraint("status IN ('draft', 'ordered', 'received', 'cancelled')", name=op.f('ck_purchase_orders_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'supplier_id'], ['suppliers.organisation_id', 'suppliers.id'], name=op.f('fk_purchase_orders_organisation_id_supplier_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_purchase_orders_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_purchase_orders')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_purchase_orders_organisation_id_id')),
    sa.UniqueConstraint('organisation_id', 'number', name=op.f('uq_purchase_orders_organisation_id_number'))
    )
    op.create_index(op.f('ix_purchase_orders_organisation_id_status_expected_on'), 'purchase_orders', ['organisation_id', 'status', 'expected_on'], unique=False)
    op.create_table('sales_leads',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('customer_id', sa.Integer(), nullable=True),
    sa.Column('source', sa.String(length=60), nullable=True),
    sa.Column('stage', sa.String(length=20), nullable=False),
    sa.Column('estimated_value', sa.Numeric(precision=14, scale=2), nullable=True),
    sa.Column('follow_up_on', sa.Date(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_sales_leads_origin')),
    sa.CheckConstraint("stage IN ('new', 'contacted', 'qualified', 'proposal', 'won', 'lost')", name=op.f('ck_sales_leads_stage')),
    sa.CheckConstraint('estimated_value >= 0', name=op.f('ck_sales_leads_value')),
    sa.ForeignKeyConstraint(['organisation_id', 'customer_id'], ['customers.organisation_id', 'customers.id'], name=op.f('fk_sales_leads_organisation_id_customer_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_sales_leads_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sales_leads')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_sales_leads_organisation_id_id'))
    )
    op.create_index(op.f('ix_sales_leads_organisation_id_stage'), 'sales_leads', ['organisation_id', 'stage'], unique=False)
    op.create_table('sales_orders',
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('customer_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('ordered_on', sa.Date(), nullable=False),
    sa.Column('promised_on', sa.Date(), nullable=True),
    sa.Column('delivered_on', sa.Date(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_sales_orders_origin')),
    sa.CheckConstraint("status IN ('placed', 'shipped', 'delivered', 'cancelled')", name=op.f('ck_sales_orders_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'customer_id'], ['customers.organisation_id', 'customers.id'], name=op.f('fk_sales_orders_organisation_id_customer_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_sales_orders_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sales_orders')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_sales_orders_organisation_id_id')),
    sa.UniqueConstraint('organisation_id', 'number', name=op.f('uq_sales_orders_organisation_id_number'))
    )
    op.create_index(op.f('ix_sales_orders_organisation_id_ordered_on'), 'sales_orders', ['organisation_id', 'ordered_on'], unique=False)
    op.create_table('user_sessions',
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_sessions_user_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('token_hash', name=op.f('pk_user_sessions'))
    )
    op.create_index(op.f('ix_user_sessions_expires_at'), 'user_sessions', ['expires_at'], unique=False)
    op.create_index(op.f('ix_user_sessions_user_id'), 'user_sessions', ['user_id'], unique=False)
    op.create_table('complaints',
    sa.Column('reference', sa.String(length=40), nullable=False),
    sa.Column('customer_id', sa.Integer(), nullable=False),
    sa.Column('sales_order_id', sa.Integer(), nullable=True),
    sa.Column('category', sa.String(length=60), nullable=False),
    sa.Column('subject', sa.String(length=200), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('priority', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('opened_on', sa.Date(), nullable=False),
    sa.Column('resolved_on', sa.Date(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(status = 'resolved') = (resolved_on IS NOT NULL)", name=op.f('ck_complaints_resolved_date')),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_complaints_origin')),
    sa.CheckConstraint("priority IN ('low', 'normal', 'high')", name=op.f('ck_complaints_priority')),
    sa.CheckConstraint("status IN ('open', 'in_progress', 'escalated', 'resolved')", name=op.f('ck_complaints_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'customer_id'], ['customers.organisation_id', 'customers.id'], name=op.f('fk_complaints_organisation_id_customer_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'sales_order_id'], ['sales_orders.organisation_id', 'sales_orders.id'], name=op.f('fk_complaints_organisation_id_sales_order_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_complaints_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_complaints')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_complaints_organisation_id_id')),
    sa.UniqueConstraint('organisation_id', 'reference', name=op.f('uq_complaints_organisation_id_reference'))
    )
    op.create_index(op.f('ix_complaints_organisation_id_status_opened_on'), 'complaints', ['organisation_id', 'status', 'opened_on'], unique=False)
    op.create_table('invoices',
    sa.Column('number', sa.String(length=40), nullable=False),
    sa.Column('direction', sa.String(length=12), nullable=False),
    sa.Column('customer_id', sa.Integer(), nullable=True),
    sa.Column('supplier_id', sa.Integer(), nullable=True),
    sa.Column('sales_order_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('issued_on', sa.Date(), nullable=False),
    sa.Column('due_on', sa.Date(), nullable=False),
    sa.Column('total', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(direction = 'receivable' AND customer_id IS NOT NULL AND supplier_id IS NULL) OR (direction = 'payable' AND supplier_id IS NOT NULL AND customer_id IS NULL)", name=op.f('ck_invoices_party_matches_direction')),
    sa.CheckConstraint("direction IN ('receivable', 'payable')", name=op.f('ck_invoices_direction')),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_invoices_origin')),
    sa.CheckConstraint("status IN ('draft', 'issued', 'void')", name=op.f('ck_invoices_status')),
    sa.CheckConstraint('due_on >= issued_on', name=op.f('ck_invoices_due_after_issue')),
    sa.CheckConstraint('total > 0', name=op.f('ck_invoices_total_positive')),
    sa.ForeignKeyConstraint(['organisation_id', 'customer_id'], ['customers.organisation_id', 'customers.id'], name=op.f('fk_invoices_organisation_id_customer_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'sales_order_id'], ['sales_orders.organisation_id', 'sales_orders.id'], name=op.f('fk_invoices_organisation_id_sales_order_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'supplier_id'], ['suppliers.organisation_id', 'suppliers.id'], name=op.f('fk_invoices_organisation_id_supplier_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_invoices_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_invoices')),
    sa.UniqueConstraint('organisation_id', 'direction', 'number', name=op.f('uq_invoices_organisation_id_direction_number')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_invoices_organisation_id_id'))
    )
    op.create_index(op.f('ix_invoices_organisation_id_direction_due_on'), 'invoices', ['organisation_id', 'direction', 'due_on'], unique=False)
    op.create_table('purchase_order_lines',
    sa.Column('order_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('unit_cost', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_purchase_order_lines_origin')),
    sa.CheckConstraint('quantity > 0 AND unit_cost >= 0', name=op.f('ck_purchase_order_lines_amounts')),
    sa.ForeignKeyConstraint(['organisation_id', 'item_id'], ['inventory_items.organisation_id', 'inventory_items.id'], name=op.f('fk_purchase_order_lines_organisation_id_item_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'order_id'], ['purchase_orders.organisation_id', 'purchase_orders.id'], name=op.f('fk_purchase_order_lines_organisation_id_order_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_purchase_order_lines_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_purchase_order_lines')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_purchase_order_lines_organisation_id_id'))
    )
    op.create_index(op.f('ix_purchase_order_lines_organisation_id_order_id'), 'purchase_order_lines', ['organisation_id', 'order_id'], unique=False)
    op.create_table('sales_order_lines',
    sa.Column('order_id', sa.Integer(), nullable=False),
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('unit_price', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_sales_order_lines_origin')),
    sa.CheckConstraint('quantity > 0 AND unit_price >= 0', name=op.f('ck_sales_order_lines_amounts')),
    sa.ForeignKeyConstraint(['organisation_id', 'item_id'], ['inventory_items.organisation_id', 'inventory_items.id'], name=op.f('fk_sales_order_lines_organisation_id_item_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'order_id'], ['sales_orders.organisation_id', 'sales_orders.id'], name=op.f('fk_sales_order_lines_organisation_id_order_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_sales_order_lines_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sales_order_lines')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_sales_order_lines_organisation_id_id'))
    )
    op.create_index(op.f('ix_sales_order_lines_organisation_id_order_id'), 'sales_order_lines', ['organisation_id', 'order_id'], unique=False)
    op.create_table('stock_movements',
    sa.Column('item_id', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('reason', sa.String(length=20), nullable=False),
    sa.Column('moved_on', sa.Date(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_stock_movements_origin')),
    sa.CheckConstraint("reason IN ('opening', 'purchase', 'sale', 'return', 'adjustment')", name=op.f('ck_stock_movements_reason')),
    sa.CheckConstraint('quantity <> 0', name=op.f('ck_stock_movements_quantity_nonzero')),
    sa.ForeignKeyConstraint(['organisation_id', 'item_id'], ['inventory_items.organisation_id', 'inventory_items.id'], name=op.f('fk_stock_movements_organisation_id_item_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_stock_movements_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_stock_movements')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_stock_movements_organisation_id_id'))
    )
    op.create_index(op.f('ix_stock_movements_organisation_id_item_id_moved_on'), 'stock_movements', ['organisation_id', 'item_id', 'moved_on'], unique=False)
    op.create_table('payments',
    sa.Column('invoice_id', sa.Integer(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('paid_on', sa.Date(), nullable=False),
    sa.Column('reference', sa.String(length=80), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_payments_origin')),
    sa.CheckConstraint('amount > 0', name=op.f('ck_payments_amount_positive')),
    sa.ForeignKeyConstraint(['organisation_id', 'invoice_id'], ['invoices.organisation_id', 'invoices.id'], name=op.f('fk_payments_organisation_id_invoice_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_payments_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_payments')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_payments_organisation_id_id'))
    )
    op.create_index(op.f('ix_payments_organisation_id_invoice_id'), 'payments', ['organisation_id', 'invoice_id'], unique=False)
    op.create_index(op.f('ix_payments_organisation_id_paid_on'), 'payments', ['organisation_id', 'paid_on'], unique=False)
    op.create_table('support_tickets',
    sa.Column('reference', sa.String(length=40), nullable=False),
    sa.Column('customer_id', sa.Integer(), nullable=False),
    sa.Column('complaint_id', sa.Integer(), nullable=True),
    sa.Column('assigned_user_id', sa.Integer(), nullable=True),
    sa.Column('subject', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('satisfaction', sa.Integer(), nullable=True),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('origin', sa.String(length=20), server_default='user_provided', nullable=False),
    sa.Column('organisation_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint('satisfaction BETWEEN 1 AND 5', name=op.f('ck_support_tickets_satisfaction')),
    sa.CheckConstraint("origin IN ('verified', 'user_provided', 'sample')", name=op.f('ck_support_tickets_origin')),
    sa.CheckConstraint("status IN ('open', 'waiting', 'closed')", name=op.f('ck_support_tickets_status')),
    sa.ForeignKeyConstraint(['organisation_id', 'assigned_user_id'], ['users.organisation_id', 'users.id'], name=op.f('fk_support_tickets_organisation_id_assigned_user_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'complaint_id'], ['complaints.organisation_id', 'complaints.id'], name=op.f('fk_support_tickets_organisation_id_complaint_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id', 'customer_id'], ['customers.organisation_id', 'customers.id'], name=op.f('fk_support_tickets_organisation_id_customer_id'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['organisation_id'], ['organisations.id'], name=op.f('fk_support_tickets_organisation_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_support_tickets')),
    sa.UniqueConstraint('organisation_id', 'id', name=op.f('uq_support_tickets_organisation_id_id')),
    sa.UniqueConstraint('organisation_id', 'reference', name=op.f('uq_support_tickets_organisation_id_reference'))
    )
    op.create_index(op.f('ix_support_tickets_organisation_id_status'), 'support_tickets', ['organisation_id', 'status'], unique=False)
    seed_roles()
    protect_audit_log()


def seed_roles() -> None:
    roles, permissions, grants = (
        sa.table(name, *(sa.column(c) for c in columns))
        for name, columns in [
            ("roles", ["key", "name"]),
            ("permissions", ["key", "description"]),
            ("role_permissions", ["role_key", "permission_key"]),
        ]
    )
    # Written out, not imported, so later edits to the app can't change this migration.
    op.bulk_insert(roles, [
        {"key": "owner", "name": "Owner"},
        {"key": "manager", "name": "Manager"},
        {"key": "staff", "name": "Staff"},
    ])
    op.bulk_insert(permissions, [
        {"key": "overview.view", "description": "See the overview dashboard and agent directory"},
        {"key": "finance.view", "description": "See invoices, expenses and other monetary records"},
        {"key": "activity.view", "description": "See the organisation's audit history"},
    ])
    everything = ["overview.view", "finance.view", "activity.view"]
    op.bulk_insert(grants, [
        {"role_key": role, "permission_key": key}
        for role, keys in [
            ("owner", everything), ("manager", everything), ("staff", ["overview.view"]),
        ]
        for key in keys
    ])


def protect_audit_log() -> None:
    """Reject edits and direct deletes. Deleting a whole organisation still cascades."""
    op.execute("""
        CREATE FUNCTION audit_logs_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'audit_logs is append-only';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_append_only()
    """)


def downgrade() -> None:
    op.drop_index(op.f('ix_support_tickets_organisation_id_status'), table_name='support_tickets')
    op.drop_table('support_tickets')
    op.drop_index(op.f('ix_payments_organisation_id_paid_on'), table_name='payments')
    op.drop_index(op.f('ix_payments_organisation_id_invoice_id'), table_name='payments')
    op.drop_table('payments')
    op.drop_index(op.f('ix_stock_movements_organisation_id_item_id_moved_on'), table_name='stock_movements')
    op.drop_table('stock_movements')
    op.drop_index(op.f('ix_sales_order_lines_organisation_id_order_id'), table_name='sales_order_lines')
    op.drop_table('sales_order_lines')
    op.drop_index(op.f('ix_purchase_order_lines_organisation_id_order_id'), table_name='purchase_order_lines')
    op.drop_table('purchase_order_lines')
    op.drop_index(op.f('ix_invoices_organisation_id_direction_due_on'), table_name='invoices')
    op.drop_table('invoices')
    op.drop_index(op.f('ix_complaints_organisation_id_status_opened_on'), table_name='complaints')
    op.drop_table('complaints')
    op.drop_index(op.f('ix_user_sessions_user_id'), table_name='user_sessions')
    op.drop_index(op.f('ix_user_sessions_expires_at'), table_name='user_sessions')
    op.drop_table('user_sessions')
    op.drop_index(op.f('ix_sales_orders_organisation_id_ordered_on'), table_name='sales_orders')
    op.drop_table('sales_orders')
    op.drop_index(op.f('ix_sales_leads_organisation_id_stage'), table_name='sales_leads')
    op.drop_table('sales_leads')
    op.drop_index(op.f('ix_purchase_orders_organisation_id_status_expected_on'), table_name='purchase_orders')
    op.drop_table('purchase_orders')
    op.drop_index(op.f('ix_leave_requests_organisation_id_status'), table_name='leave_requests')
    op.drop_table('leave_requests')
    op.drop_index(op.f('ix_job_applications_organisation_id_job_opening_id'), table_name='job_applications')
    op.drop_table('job_applications')
    op.drop_table('inventory_items')
    op.drop_table('compliance_documents')
    op.drop_table('attendance')
    op.drop_table('users')
    op.drop_table('suppliers')
    op.drop_table('role_permissions')
    op.drop_table('marketing_campaigns')
    op.drop_table('job_openings')
    op.drop_index(op.f('ix_expenses_organisation_id_incurred_on'), table_name='expenses')
    op.drop_table('expenses')
    op.drop_table('employees')
    op.drop_table('customers')
    op.drop_index(op.f('ix_compliance_requirements_organisation_id_due_on'), table_name='compliance_requirements')
    op.drop_table('compliance_requirements')
    op.drop_table('business_documents')
    op.drop_index(op.f('ix_audit_logs_organisation_id_id'), table_name='audit_logs')
    op.drop_table('audit_logs')
    op.drop_table('roles')
    op.drop_table('permissions')
    op.drop_table('organisations')
    op.execute("DROP FUNCTION audit_logs_append_only()")
