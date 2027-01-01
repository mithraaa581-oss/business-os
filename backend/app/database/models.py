"""Relational schema.

Tenant separation is enforced by the database as well as by queries: every
business table carries organisation_id, and links between business tables use
composite foreign keys (organisation_id, x_id), so a row can never reference
another organisation's record.

Two values are deliberately not stored because they can be derived:
whether an invoice is paid or overdue (from payments and due_date) and the
quantity on hand (from stock movements).

A table for notifications is added in the phase that first writes to it.
"""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column, relationship

Money = Numeric(14, 2)
Quantity = Numeric(14, 3)


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


def one_of(column: str, *values: str) -> CheckConstraint:
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})", name=column)


def link(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    """A foreign key that also requires both rows to share an organisation."""
    return ForeignKeyConstraint(
        ["organisation_id", column], [f"{table}.organisation_id", f"{table}.id"], ondelete=ondelete
    )


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class BusinessRecord(Timestamps):
    """Columns and constraints shared by every organisation-owned table."""

    __extra__: tuple[Any, ...] = ()

    id: Mapped[int] = mapped_column(primary_key=True)
    # verified: checked against a source. user_provided: entered, unchecked. sample: demo data.
    origin: Mapped[str] = mapped_column(String(20), server_default="user_provided")

    @declared_attr
    def organisation_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))

    @declared_attr.directive
    def __table_args__(cls):
        return (
            UniqueConstraint("organisation_id", "id"),
            one_of("origin", "verified", "user_provided", "sample"),
            *cls.__extra__,
        )


# --- Identity and access ---------------------------------------------------


class Organisation(Timestamps, Base):
    __tablename__ = "organisations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    currency: Mapped[str] = mapped_column(String(3))
    timezone: Mapped[str] = mapped_column(String(64))
    is_demo: Mapped[bool] = mapped_column(server_default="false")


class Role(Base):
    __tablename__ = "roles"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    permissions: Mapped[list["Permission"]] = relationship(secondary="role_permissions")


class Permission(Base):
    __tablename__ = "permissions"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_key: Mapped[str] = mapped_column(
        ForeignKey("roles.key", ondelete="CASCADE"), primary_key=True
    )
    permission_key: Mapped[str] = mapped_column(
        ForeignKey("permissions.key", ondelete="CASCADE"), primary_key=True
    )


class User(Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role_key: Mapped[str] = mapped_column(ForeignKey("roles.key"))
    is_active: Mapped[bool] = mapped_column(server_default="true")

    organisation: Mapped[Organisation] = relationship()
    role: Mapped[Role] = relationship()


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)

    user: Mapped[User] = relationship()


class Passkey(Base):
    """A device that may sign someone in by fingerprint, face or PIN. Holds only its public key:
    the fingerprint itself never leaves the device."""

    __tablename__ = "passkeys"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger)
    device: Mapped[str] = mapped_column(String(80))
    site: Mapped[str] = mapped_column(String(253))  # the address it was made at, and only works at
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()


class DevicePin(Base):
    """A short PIN that works only with the secret in one browser's cookie."""

    __tablename__ = "device_pins"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    pin_hash: Mapped[str] = mapped_column(String(255))
    device: Mapped[str] = mapped_column(String(80))
    failures: Mapped[int] = mapped_column(server_default="0")  # wrong tries since the last right one
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()


class PasskeyChallenge(Base):
    """A random number a device must sign. Each works once, for a few minutes."""

    __tablename__ = "passkey_challenges"

    challenge_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Whose new passkey it is for. Empty when signing in, as nobody is known yet.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class EmailSender(Base):
    """The address someone says they will email a problem from, so a plain email finds their page."""

    __tablename__ = "email_senders"

    address: Mapped[str] = mapped_column(String(254), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()


class AuditLog(Base):
    """Append-only and chained: triggers reject changes and hash each entry with the one before."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index(None, "organisation_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    actor_type: Mapped[str] = mapped_column(String(20))  # user, agent or system
    actor_name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(80))
    summary: Mapped[str] = mapped_column(String(300))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set by a trigger from this entry and the one before it. See migration 0007.
    entry_hash: Mapped[str] = mapped_column(String(64), server_default=FetchedValue())


# --- Files -----------------------------------------------------------------


class StoredFile(Base):
    __tablename__ = "stored_files"
    __table_args__ = (CheckConstraint("size > 0", name="size"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[str] = mapped_column(String(120))
    finished: Mapped[bool] = mapped_column(server_default="false")  # every part has arrived
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FilePart(Base):
    __tablename__ = "file_parts"

    file_id: Mapped[int] = mapped_column(
        ForeignKey("stored_files.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    data: Mapped[bytes] = mapped_column(LargeBinary)


# --- Administration --------------------------------------------------------


class Customer(BusinessRecord, Base):
    __tablename__ = "customers"

    name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(40))
    segment: Mapped[str | None] = mapped_column(String(60))


class Supplier(BusinessRecord, Base):
    __tablename__ = "suppliers"
    __extra__ = (CheckConstraint("lead_time_days >= 0", name="lead_time"),)

    name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(40))
    lead_time_days: Mapped[int | None] = mapped_column(Integer)


class BusinessDocument(BusinessRecord, Base):
    __tablename__ = "business_documents"

    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60))
    storage_key: Mapped[str | None] = mapped_column(String(300))
    media_type: Mapped[str | None] = mapped_column(String(100))
    document_date: Mapped[date | None] = mapped_column(Date)


class SalesOrder(BusinessRecord, Base):
    __tablename__ = "sales_orders"
    __extra__ = (
        UniqueConstraint("organisation_id", "number"),
        link("customer_id", "customers"),
        one_of("status", "placed", "shipped", "delivered", "cancelled"),
        Index(None, "organisation_id", "ordered_on"),
    )

    number: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    ordered_on: Mapped[date] = mapped_column(Date)
    promised_on: Mapped[date | None] = mapped_column(Date)
    delivered_on: Mapped[date | None] = mapped_column(Date)


# --- Finance ---------------------------------------------------------------


class Invoice(BusinessRecord, Base):
    __tablename__ = "invoices"
    __extra__ = (
        UniqueConstraint("organisation_id", "direction", "number"),
        link("customer_id", "customers"),
        link("supplier_id", "suppliers"),
        link("sales_order_id", "sales_orders"),
        one_of("direction", "receivable", "payable"),
        one_of("status", "draft", "issued", "void"),
        CheckConstraint("total > 0", name="total_positive"),
        CheckConstraint("due_on >= issued_on", name="due_after_issue"),
        CheckConstraint(
            "(direction = 'receivable' AND customer_id IS NOT NULL AND supplier_id IS NULL) OR "
            "(direction = 'payable' AND supplier_id IS NOT NULL AND customer_id IS NULL)",
            name="party_matches_direction",
        ),
        Index(None, "organisation_id", "direction", "due_on"),
    )

    number: Mapped[str] = mapped_column(String(40))
    direction: Mapped[str] = mapped_column(String(12))
    customer_id: Mapped[int | None]
    supplier_id: Mapped[int | None]
    sales_order_id: Mapped[int | None]
    status: Mapped[str] = mapped_column(String(12))
    issued_on: Mapped[date] = mapped_column(Date)
    due_on: Mapped[date] = mapped_column(Date)
    total: Mapped[Decimal] = mapped_column(Money)


class Payment(BusinessRecord, Base):
    __tablename__ = "payments"
    __extra__ = (
        link("invoice_id", "invoices"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index(None, "organisation_id", "invoice_id"),
        Index(None, "organisation_id", "paid_on"),
    )

    invoice_id: Mapped[int]
    amount: Mapped[Decimal] = mapped_column(Money)
    paid_on: Mapped[date] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(80))


class Expense(BusinessRecord, Base):
    """Operating expenses. Stock purchases are payable invoices, not expenses."""

    __tablename__ = "expenses"
    __extra__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        Index(None, "organisation_id", "incurred_on"),
    )

    description: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(60))
    department: Mapped[str | None] = mapped_column(String(60))
    amount: Mapped[Decimal] = mapped_column(Money)
    incurred_on: Mapped[date] = mapped_column(Date)
    is_recurring: Mapped[bool] = mapped_column(server_default="false")


# --- Inventory -------------------------------------------------------------


class InventoryItem(BusinessRecord, Base):
    __tablename__ = "inventory_items"
    __extra__ = (
        UniqueConstraint("organisation_id", "sku"),
        link("supplier_id", "suppliers"),
        CheckConstraint("reorder_point >= 0", name="reorder_point"),
        CheckConstraint("reorder_quantity > 0", name="reorder_quantity"),
        CheckConstraint("unit_cost >= 0 AND unit_price >= 0", name="prices"),
    )

    sku: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(160))
    supplier_id: Mapped[int | None]
    unit_cost: Mapped[Decimal] = mapped_column(Money)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    reorder_point: Mapped[Decimal] = mapped_column(Quantity)
    reorder_quantity: Mapped[Decimal] = mapped_column(Quantity)
    is_active: Mapped[bool] = mapped_column(server_default="true")


class StockMovement(BusinessRecord, Base):
    __tablename__ = "stock_movements"
    __extra__ = (
        link("item_id", "inventory_items"),
        one_of("reason", "opening", "purchase", "sale", "return", "adjustment"),
        CheckConstraint("quantity <> 0", name="quantity_nonzero"),
        Index(None, "organisation_id", "item_id", "moved_on"),
    )

    item_id: Mapped[int]
    quantity: Mapped[Decimal] = mapped_column(Quantity)  # positive in, negative out
    reason: Mapped[str] = mapped_column(String(20))
    moved_on: Mapped[date] = mapped_column(Date)


class SalesOrderLine(BusinessRecord, Base):
    __tablename__ = "sales_order_lines"
    __extra__ = (
        link("order_id", "sales_orders", "CASCADE"),
        link("item_id", "inventory_items"),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="amounts"),
        Index(None, "organisation_id", "order_id"),
    )

    order_id: Mapped[int]
    item_id: Mapped[int]
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    unit_price: Mapped[Decimal] = mapped_column(Money)


class PurchaseOrder(BusinessRecord, Base):
    __tablename__ = "purchase_orders"
    __extra__ = (
        UniqueConstraint("organisation_id", "number"),
        link("supplier_id", "suppliers"),
        one_of("status", "draft", "ordered", "received", "cancelled"),
        Index(None, "organisation_id", "status", "expected_on"),
    )

    number: Mapped[str] = mapped_column(String(40))
    supplier_id: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    ordered_on: Mapped[date | None] = mapped_column(Date)
    expected_on: Mapped[date | None] = mapped_column(Date)
    received_on: Mapped[date | None] = mapped_column(Date)


class PurchaseOrderLine(BusinessRecord, Base):
    __tablename__ = "purchase_order_lines"
    __extra__ = (
        link("order_id", "purchase_orders", "CASCADE"),
        link("item_id", "inventory_items"),
        CheckConstraint("quantity > 0 AND unit_cost >= 0", name="amounts"),
        Index(None, "organisation_id", "order_id"),
    )

    order_id: Mapped[int]
    item_id: Mapped[int]
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    unit_cost: Mapped[Decimal] = mapped_column(Money)


# --- Customer service ------------------------------------------------------


class Complaint(BusinessRecord, Base):
    __tablename__ = "complaints"
    __extra__ = (
        UniqueConstraint("organisation_id", "reference"),
        link("customer_id", "customers"),
        link("sales_order_id", "sales_orders"),
        one_of("priority", "low", "normal", "high"),
        one_of("status", "open", "in_progress", "escalated", "resolved"),
        CheckConstraint("(status = 'resolved') = (resolved_on IS NOT NULL)", name="resolved_date"),
        Index(None, "organisation_id", "status", "opened_on"),
    )

    reference: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[int]
    sales_order_id: Mapped[int | None]
    category: Mapped[str] = mapped_column(String(60))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20))
    opened_on: Mapped[date] = mapped_column(Date)
    resolved_on: Mapped[date | None] = mapped_column(Date)


class SupportTicket(BusinessRecord, Base):
    __tablename__ = "support_tickets"
    __extra__ = (
        UniqueConstraint("organisation_id", "reference"),
        link("customer_id", "customers"),
        link("complaint_id", "complaints"),
        link("assigned_user_id", "users"),
        one_of("status", "open", "waiting", "closed"),
        CheckConstraint("satisfaction BETWEEN 1 AND 5", name="satisfaction"),
        Index(None, "organisation_id", "status"),
    )

    reference: Mapped[str] = mapped_column(String(40))
    customer_id: Mapped[int]
    complaint_id: Mapped[int | None]
    assigned_user_id: Mapped[int | None]
    subject: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))
    satisfaction: Mapped[int | None] = mapped_column(Integer)


# --- Employees and HR ------------------------------------------------------


class Employee(BusinessRecord, Base):
    """Holds only what HR features use: no birth date, address or identity numbers."""

    __tablename__ = "employees"
    __extra__ = (
        UniqueConstraint("organisation_id", "employee_code"),
        CheckConstraint("monthly_salary >= 0", name="salary"),
    )

    employee_code: Mapped[str] = mapped_column(String(40))
    full_name: Mapped[str] = mapped_column(String(120))
    job_title: Mapped[str] = mapped_column(String(120))
    department: Mapped[str] = mapped_column(String(60))
    started_on: Mapped[date] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)
    monthly_salary: Mapped[Decimal | None] = mapped_column(Money)


class JobOpening(BusinessRecord, Base):
    __tablename__ = "job_openings"
    __extra__ = (one_of("status", "open", "closed"),)

    title: Mapped[str] = mapped_column(String(120))
    department: Mapped[str] = mapped_column(String(60))
    # Published criteria that applications are matched against.
    criteria: Mapped[list[Any]] = mapped_column(JSONB, server_default="[]")
    status: Mapped[str] = mapped_column(String(20))


class JobApplication(BusinessRecord, Base):
    __tablename__ = "job_applications"
    __extra__ = (
        link("job_opening_id", "job_openings"),
        link("resume_document_id", "business_documents"),
        link("decided_by_user_id", "users"),
        one_of("status", "received", "in_review", "interview", "hired", "declined"),
        # Hiring outcomes always name the person who made them.
        CheckConstraint(
            "status NOT IN ('hired', 'declined') OR decided_by_user_id IS NOT NULL",
            name="human_decision",
        ),
        Index(None, "organisation_id", "job_opening_id"),
    )

    job_opening_id: Mapped[int]
    candidate_name: Mapped[str] = mapped_column(String(120))
    candidate_email: Mapped[str | None] = mapped_column(String(254))
    resume_document_id: Mapped[int | None]
    status: Mapped[str] = mapped_column(String(20))
    decided_by_user_id: Mapped[int | None]
    applied_on: Mapped[date] = mapped_column(Date)


class Attendance(BusinessRecord, Base):
    __tablename__ = "attendance"
    __extra__ = (
        UniqueConstraint("organisation_id", "employee_id", "work_date"),
        link("employee_id", "employees"),
        one_of("status", "present", "absent", "leave"),
    )

    employee_id: Mapped[int]
    work_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    checked_in: Mapped[time | None] = mapped_column(Time)
    checked_out: Mapped[time | None] = mapped_column(Time)


class LeaveRequest(BusinessRecord, Base):
    __tablename__ = "leave_requests"
    __extra__ = (
        link("employee_id", "employees"),
        link("decided_by_user_id", "users"),
        one_of("status", "pending", "approved", "declined", "cancelled"),
        CheckConstraint("ends_on >= starts_on", name="dates"),
        CheckConstraint(
            "status NOT IN ('approved', 'declined') OR decided_by_user_id IS NOT NULL",
            name="human_decision",
        ),
        Index(None, "organisation_id", "status"),
    )

    employee_id: Mapped[int]
    leave_type: Mapped[str] = mapped_column(String(40))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    decided_by_user_id: Mapped[int | None]


# --- Compliance ------------------------------------------------------------


class ComplianceRequirement(BusinessRecord, Base):
    """Configured by the organisation. `source` is mandatory: nothing is inferred."""

    __tablename__ = "compliance_requirements"
    __extra__ = (
        CheckConstraint("length(trim(source)) > 0", name="source_present"),
        Index(None, "organisation_id", "due_on"),
    )

    title: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(300))
    due_on: Mapped[date] = mapped_column(Date)
    needs_document: Mapped[bool] = mapped_column(server_default="true")
    completed_on: Mapped[date | None] = mapped_column(Date)


class ComplianceDocument(BusinessRecord, Base):
    __tablename__ = "compliance_documents"
    __extra__ = (
        UniqueConstraint("organisation_id", "requirement_id", "document_id"),
        link("requirement_id", "compliance_requirements", "CASCADE"),
        link("document_id", "business_documents"),
    )

    requirement_id: Mapped[int]
    document_id: Mapped[int]


# --- Sales and marketing ---------------------------------------------------


class SalesLead(BusinessRecord, Base):
    __tablename__ = "sales_leads"
    __extra__ = (
        link("customer_id", "customers"),
        one_of("stage", "new", "contacted", "qualified", "proposal", "won", "lost"),
        CheckConstraint("estimated_value >= 0", name="value"),
        Index(None, "organisation_id", "stage"),
    )

    name: Mapped[str] = mapped_column(String(160))
    customer_id: Mapped[int | None]
    source: Mapped[str | None] = mapped_column(String(60))
    stage: Mapped[str] = mapped_column(String(20))
    estimated_value: Mapped[Decimal | None] = mapped_column(Money)
    follow_up_on: Mapped[date | None] = mapped_column(Date)


class MarketingCampaign(BusinessRecord, Base):
    __tablename__ = "marketing_campaigns"
    __extra__ = (
        CheckConstraint("spend >= 0 AND impressions >= 0 AND clicks >= 0", name="metrics"),
        CheckConstraint("clicks <= impressions", name="clicks_within_impressions"),
    )

    name: Mapped[str] = mapped_column(String(160))
    channel: Mapped[str] = mapped_column(String(60))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    spend: Mapped[Decimal] = mapped_column(Money, server_default="0")
    impressions: Mapped[int] = mapped_column(server_default="0")
    clicks: Mapped[int] = mapped_column(server_default="0")
    leads_generated: Mapped[int] = mapped_column(server_default="0")


# --- Assistant -------------------------------------------------------------


class AssistantRequest(Base):
    """A question put to BIZIQ, handled by the Orchestrator."""

    __tablename__ = "assistant_requests"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        link("user_id", "users", "CASCADE"),
        link("follows_id", "assistant_requests", "CASCADE"),
        one_of("status", "running", "completed", "failed"),
        CheckConstraint("(status = 'completed') = (answer IS NOT NULL)", name="answer_present"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error_present"),
        Index(None, "organisation_id", "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    user_id: Mapped[int]
    follows_id: Mapped[int | None]  # the question this one follows up
    question: Mapped[str] = mapped_column(Text)
    solve: Mapped[bool] = mapped_column(server_default="false")  # a problem to act on, not a question
    plan: Mapped[list] = mapped_column(JSONB, server_default="[]")  # agents BIZIQ chose, and why
    actions: Mapped[list] = mapped_column(JSONB, server_default="[]")  # what it put on Approvals
    status: Mapped[str] = mapped_column(String(20))
    answer: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(String(300))
    model: Mapped[str | None] = mapped_column(String(80))  # as reported by the provider
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Agent tasks -----------------------------------------------------------


class AgentTask(Base):
    """One request to one agent, and what came of it.

    A task an agent hands to another agent has a parent; both keep the same requesting
    user, whose permissions apply all the way down.
    """

    __tablename__ = "agent_tasks"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        link("parent_id", "agent_tasks", "CASCADE"),
        link("request_id", "assistant_requests", "CASCADE"),
        link("autopilot_run_id", "autopilot_runs", "CASCADE"),
        link("requested_by_user_id", "users"),
        one_of("priority", "low", "normal", "high"),
        one_of(
            "status", "pending", "running", "waiting_approval", "completed", "failed", "cancelled"
        ),
        CheckConstraint("(status = 'completed') = (result IS NOT NULL)", name="result_present"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error_present"),
        Index(None, "organisation_id", "agent_key", "id"),
        Index(None, "organisation_id", "parent_id"),
        Index(None, "organisation_id", "request_id"),
        Index(None, "organisation_id", "autopilot_run_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    parent_id: Mapped[int | None]
    request_id: Mapped[int | None]  # set when the Orchestrator asked for it
    autopilot_run_id: Mapped[int | None]  # set when Autopilot asked for it
    requested_by_user_id: Mapped[int]
    requested_by_agent: Mapped[str | None] = mapped_column(String(40))
    agent_key: Mapped[str] = mapped_column(String(40))
    capability: Mapped[str] = mapped_column(String(60))
    inputs: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    priority: Mapped[str] = mapped_column(String(10), server_default="normal")
    status: Mapped[str] = mapped_column(String(20), server_default="pending")
    attempts: Mapped[int] = mapped_column(server_default="0")
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentTaskDependency(Base):
    """`task_id` needed the result of `depends_on_id`."""

    __tablename__ = "agent_task_dependencies"
    __table_args__ = (
        link("task_id", "agent_tasks", "CASCADE"),
        link("depends_on_id", "agent_tasks", "CASCADE"),
        CheckConstraint("task_id <> depends_on_id", name="not_itself"),
    )

    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    task_id: Mapped[int] = mapped_column(primary_key=True)
    depends_on_id: Mapped[int] = mapped_column(primary_key=True)


# --- Approvals -------------------------------------------------------------


class Approval(Base):
    """Something an agent prepared that needs a person's decision."""

    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        link("requested_by_user_id", "users", "CASCADE"),
        link("decided_by_user_id", "users", "CASCADE"),
        link("task_id", "agent_tasks", "CASCADE"),
        one_of("status", "pending", "approved", "rejected", "done"),
        CheckConstraint(
            "(status = 'pending') = (decided_by_user_id IS NULL)", name="human_decision"
        ),
        # The same order, message or request can't be waiting twice.
        Index("uq_approvals_open_subject", "organisation_id", "subject", unique=True,
              postgresql_where=text("status IN ('pending', 'approved')")),
        Index(None, "organisation_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(80))  # e.g. purchase_order:12
    title: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text)  # why Autopilot suggests it
    status: Mapped[str] = mapped_column(String(20))
    requested_by_user_id: Mapped[int]
    task_id: Mapped[int]
    decided_by_user_id: Mapped[int | None]
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Workflows -------------------------------------------------------------


class Workflow(Timestamps, Base):
    """Agent tasks in order. Runs with its owner's permissions."""

    __tablename__ = "workflows"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        link("owner_user_id", "users", "CASCADE"),
        Index("ix_workflows_due", "next_run_at", postgresql_where=text("is_active")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    owner_user_id: Mapped[int]
    name: Mapped[str] = mapped_column(String(80))
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    schedule: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    is_active: Mapped[bool]
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    organisation: Mapped[Organisation] = relationship(viewonly=True)
    owner: Mapped[User] = relationship(viewonly=True)


class WorkflowRun(Base):
    """One run, with each step as it was at the time and what came of it."""

    __tablename__ = "workflow_runs"
    __table_args__ = (
        link("workflow_id", "workflows", "CASCADE"),
        one_of("trigger", "person", "schedule"),
        one_of("status", "running", "completed", "partial", "failed"),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished"),
        Index("uq_workflow_runs_running", "workflow_id", unique=True,
              postgresql_where=text("status = 'running'")),
        Index(None, "organisation_id", "workflow_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    workflow_id: Mapped[int]
    trigger: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Autopilot -------------------------------------------------------------


class Autopilot(Timestamps, Base):
    """Whether BIZIQ watches this organisation. Works with its owner's permissions."""

    __tablename__ = "autopilots"
    __table_args__ = (link("owner_user_id", "users", "CASCADE"),)

    organisation_id: Mapped[int] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    owner_user_id: Mapped[int]
    is_active: Mapped[bool]
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seen: Mapped[dict[str, str]] = mapped_column(JSONB)  # alert id to its severity when looked into

    owner: Mapped[User] = relationship(viewonly=True)
    organisation: Mapped[Organisation] = relationship(viewonly=True)


class AutopilotRun(Base):
    """One investigation: the alerts that started it and what BIZIQ decided about each."""

    __tablename__ = "autopilot_runs"
    __table_args__ = (
        UniqueConstraint("organisation_id", "id"),
        link("user_id", "users", "CASCADE"),
        one_of("trigger", "person", "watch"),
        one_of("status", "running", "completed", "failed"),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished"),
        CheckConstraint("(status = 'completed') = (summary IS NOT NULL)", name="summary_present"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error_present"),
        Index("uq_autopilot_runs_running", "organisation_id", unique=True,
              postgresql_where=text("status = 'running'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    user_id: Mapped[int]  # whose permissions it used
    trigger: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    alerts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    decisions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    summary: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(String(300))
    model: Mapped[str | None] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(server_default="0")
    output_tokens: Mapped[int] = mapped_column(server_default="0")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(viewonly=True)


# --- Early warnings and collaborations -------------------------------------


class AlertReview(Base):
    """Someone has looked at a warning. It counts again if the warning gets more serious."""

    __tablename__ = "alert_reviews"
    __table_args__ = (
        link("user_id", "users", "CASCADE"),
        one_of("severity", "critical", "warning", "info"),
    )

    organisation_id: Mapped[int] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    alert_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    severity: Mapped[str] = mapped_column(String(10))
    user_id: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped[User] = relationship(viewonly=True)


class Collaboration(Base):
    """Several agents working through one business problem. Each step links to its real task."""

    __tablename__ = "collaborations"
    __table_args__ = (
        link("user_id", "users", "CASCADE"),
        one_of("status", "running", "completed", "partial", "failed"),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished"),
        Index(None, "organisation_id", "id"),
        Index("uq_collaborations_running", "organisation_id", "user_id", unique=True,
              postgresql_where=text("status = 'running'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"))
    user_id: Mapped[int]  # whose permissions it uses
    playbook: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(viewonly=True)
