"""
SQLAlchemy ORM models for Mony financial dashboard application.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum as SQLEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


# ============================================================================
# Enums
# ============================================================================


class AccountType(str, Enum):
    """Account types available to users."""

    CHECKING = "checking"
    SAVINGS = "savings"
    CREDIT_CARD = "credit_card"
    INVESTMENT = "investment"
    CASH = "cash"


class TransactionType(str, Enum):
    """Transaction types."""

    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"
    INVESTMENT = "investment"
    REFUND = "refund"


class TransactionSource(str, Enum):
    """Origin of a transaction record."""

    MANUAL = "manual"
    OPEN_FINANCE = "open_finance"


class LinkedAccountSyncStatus(str, Enum):
    """Sync status of an Open Finance linked account."""

    IDLE = "idle"
    SYNCING = "syncing"
    ERROR = "error"


class SyncJobStatus(str, Enum):
    """Status of a transaction sync job."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class LimitType(str, Enum):
    """Spending limit types."""

    CATEGORY = "category"
    ACCOUNT = "account"
    TOTAL = "total"


class LimitPeriod(str, Enum):
    """Spending limit periods."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class NotificationType(str, Enum):
    """Notification types."""

    LIMIT_ALERT = "limit_alert"
    GOAL_PROGRESS = "goal_progress"
    DAILY_SUMMARY = "daily_summary"
    CUSTOM = "custom"


class UserPlan(str, Enum):
    """User subscription plans (like Pierre Finance)."""

    BASIC = "basic"  # Free tier
    PRO = "pro"  # Professional
    PREMIUM = "premium"  # Enterprise


# ============================================================================
# Models
# ============================================================================


class User(Base):
    """User account model."""

    __tablename__ = "users"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    phone = Column(String(20))
    preferred_currency = Column(String(3), default="BRL")
    timezone = Column(String(50), default="America/Sao_Paulo")
    is_email_verified = Column(Boolean, default=False)

    # Subscription Plan (Pierre Finance like)
    plan = Column(SQLEnum(UserPlan), default=UserPlan.BASIC)
    plan_started_at = Column(DateTime, default=datetime.utcnow)
    plan_expires_at = Column(DateTime)  # NULL = no expiration

    # Security
    last_login_at = Column(DateTime)
    last_login_ip = Column(String(45))
    two_factor_enabled = Column(Boolean, default=False)
    two_factor_secret = Column(String(32))

    # Account Lockout (after 5 failed login attempts)
    is_locked = Column(Boolean, default=False)
    locked_until = Column(DateTime, nullable=True)
    failed_login_attempts = Column(Integer, default=0)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    deleted_at = Column(DateTime, nullable=True, index=True)

    # Relationships
    accounts = relationship("Account", back_populates="user", cascade="all, delete-orphan")
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete-orphan")
    categories = relationship("Category", back_populates="user", cascade="all, delete-orphan")
    spending_limits = relationship("SpendingLimit", back_populates="user", cascade="all, delete-orphan")
    goals = relationship("Goal", back_populates="user", cascade="all, delete-orphan")
    receipts = relationship("Receipt", back_populates="user", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")
    audit_log = relationship("AuditLog", back_populates="user", cascade="all, delete-orphan")
    subscription_history = relationship("SubscriptionHistory", back_populates="user", cascade="all, delete-orphan")

    @hybrid_property
    def is_plan_active(self):
        """Check if subscription plan is currently active."""
        if self.plan_expires_at is None:
            return True
        return self.plan_expires_at > datetime.utcnow()

    def __repr__(self):
        return f"<User {self.email} ({self.plan.value})>"


class Account(Base):
    """User account (checking, savings, credit card, etc.)."""

    __tablename__ = "accounts"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(100), nullable=False)
    type = Column(SQLEnum(AccountType), nullable=False)
    balance = Column(Numeric(15, 2), default=0.00)
    currency = Column(String(3), default="BRL")
    icon = Column(String(50))
    color = Column(String(7))
    is_default = Column(Boolean, default=False)
    sort_order = Column(Float)
    user_edited = Column(Boolean, default=False, nullable=False)
    origin_metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    deleted_at = Column(DateTime, nullable=True)

    # Indexes
    __table_args__ = (
        Index("idx_accounts_user_id", "user_id"),
        Index("idx_accounts_user_default", "user_id", "is_default"),
        UniqueConstraint("user_id", "name", name="uq_accounts_user_name"),
    )

    # Relationships
    user = relationship("User", back_populates="accounts")
    transactions = relationship("Transaction", back_populates="account")

    def __repr__(self):
        return f"<Account {self.name} ({self.type.value})>"


class Category(Base):
    """Hierarchical transaction categories."""

    __tablename__ = "categories"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    name = Column(String(100), nullable=False)
    slug = Column(String(100))
    description = Column(Text)
    icon = Column(String(50))
    color = Column(String(7))
    is_system = Column(Boolean, default=False)
    parent_id = Column(PG_UUID(as_uuid=True), ForeignKey("categories.id"))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    deleted_at = Column(DateTime, nullable=True)

    # Indexes
    __table_args__ = (
        Index("idx_categories_user_id", "user_id"),
        Index("idx_categories_parent_id", "parent_id"),
        UniqueConstraint("user_id", "slug", name="uq_categories_user_slug"),
    )

    # Relationships
    user = relationship("User", back_populates="categories")
    transactions = relationship("TransactionCategory", back_populates="category")
    parent = relationship("Category", remote_side=[id], backref="subcategories")

    def __repr__(self):
        return f"<Category {self.name}>"


class Transaction(Base):
    """Financial transaction (income, expense, transfer, etc.)."""

    __tablename__ = "transactions"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False
    )
    type = Column(SQLEnum(TransactionType), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    currency = Column(String(3), default="BRL")
    description = Column(String(255), nullable=False)
    notes = Column(Text)
    transaction_date = Column(Date, nullable=False)
    merchant_name = Column(String(255))
    is_recurring = Column(Boolean, default=False)
    recurring_pattern = Column(String(50))
    is_reconciled = Column(Boolean, default=False)

    # Origin tracking — `manual` for user-entered, `open_finance` for synced via OF API.
    # external_id is the bank-side transaction ID; populated only when source != manual.
    source = Column(String(20), nullable=False, default=TransactionSource.MANUAL.value)
    external_id = Column(String(200), nullable=True)
    tags = Column(JSON, nullable=True, default=list)
    parent_transaction_id = Column(PG_UUID(as_uuid=True), nullable=True)

    # Payment method & credit-card invoice installment tracking
    payment_method = Column(String(30), nullable=True)
    installment_number = Column(Integer, nullable=True)
    installment_total = Column(Integer, nullable=True)
    statement_month = Column(String(7), nullable=True)  # YYYY-MM billing month
    original_purchase_date = Column(Date, nullable=True)
    dedup_hash = Column(String(64), nullable=True)
    user_edited = Column(Boolean, default=False, nullable=False)
    origin_metadata = Column(JSON, nullable=True)
    ai_reviewed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    deleted_at = Column(DateTime, nullable=True)

    # Constraints
    # Note: The dedup uniqueness on (user_id, external_id, source) WHERE external_id IS NOT NULL
    # is enforced via a partial unique index created in the Alembic migration — partial indexes
    # cannot be expressed via SQLAlchemy's UniqueConstraint declaratively in a portable way.
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_transaction_amount_positive"),
        Index("idx_transactions_user_date", "user_id", "transaction_date"),
        Index("idx_transactions_account_date", "account_id", "transaction_date"),
        Index("idx_transactions_type", "type"),
        Index("idx_transactions_source", "source"),
        Index("idx_transactions_user_dedup_hash", "user_id", "dedup_hash"),
    )

    # Relationships
    user = relationship("User", back_populates="transactions")
    account = relationship("Account", back_populates="transactions")
    categories = relationship("TransactionCategory", back_populates="transaction", cascade="all, delete-orphan")
    receipt = relationship("Receipt", back_populates="transaction", uselist=False)

    def __repr__(self):
        return f"<Transaction {self.type.value} {self.amount} {self.currency}>"


class TransactionCategory(Base):
    """Junction table for transaction-category many-to-many relationship."""

    __tablename__ = "transaction_categories"

    transaction_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("transactions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    category_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    percentage = Column(Numeric(5, 2), default=100.00)

    # Constraints
    __table_args__ = (CheckConstraint("percentage > 0 AND percentage <= 100", name="ck_percentage_range"),)

    # Relationships
    transaction = relationship("Transaction", back_populates="categories")
    category = relationship("Category", back_populates="transactions")

    def __repr__(self):
        return f"<TransactionCategory {self.percentage}%>"


class SpendingLimit(Base):
    """User-defined spending limits with alerts."""

    __tablename__ = "spending_limits"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category_id = Column(PG_UUID(as_uuid=True), ForeignKey("categories.id", ondelete="CASCADE"))
    limit_type = Column(SQLEnum(LimitType), nullable=False)
    period = Column(SQLEnum(LimitPeriod), default=LimitPeriod.MONTHLY)
    limit_amount = Column(Numeric(15, 2), nullable=False)
    current_spent = Column(Numeric(15, 2), default=0.00)
    alert_threshold = Column(Numeric(5, 2), default=80.00)
    is_active = Column(Boolean, default=True)
    start_date = Column(Date)
    end_date = Column(Date)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Constraints
    __table_args__ = (
        CheckConstraint("limit_amount > 0", name="ck_limit_amount_positive"),
        CheckConstraint("alert_threshold > 0 AND alert_threshold <= 100", name="ck_alert_threshold_range"),
        Index("idx_spending_limits_user_active", "user_id", "is_active"),
        Index("idx_spending_limits_period", "period"),
    )

    # Relationships
    user = relationship("User", back_populates="spending_limits")
    category = relationship("Category")

    @hybrid_property
    def percentage_used(self):
        """Calculate percentage of limit used."""
        if self.limit_amount == 0:
            return 0
        return (float(self.current_spent) / float(self.limit_amount)) * 100

    def __repr__(self):
        return f"<SpendingLimit {self.period.value} {self.limit_amount} {self.percentage_used:.1f}%>"


class Goal(Base):
    """Savings goals with progress tracking."""

    __tablename__ = "goals"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    target_amount = Column(Numeric(15, 2), nullable=False)
    current_amount = Column(Numeric(15, 2), default=0.00)
    currency = Column(String(3), default="BRL")
    category_id = Column(PG_UUID(as_uuid=True), ForeignKey("categories.id"))
    target_date = Column(Date)
    icon = Column(String(50))
    color = Column(String(7))
    is_active = Column(Boolean, default=True)
    achieved_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Constraints
    __table_args__ = (
        CheckConstraint("target_amount > 0", name="ck_goal_target_positive"),
        CheckConstraint("current_amount >= 0", name="ck_goal_current_non_negative"),
        Index("idx_goals_user_active", "user_id", "is_active"),
        Index("idx_goals_target_date", "target_date"),
    )

    # Relationships
    user = relationship("User", back_populates="goals")
    category = relationship("Category")

    @hybrid_property
    def percentage_achieved(self):
        """Calculate percentage of goal achieved."""
        if self.target_amount == 0:
            return 0
        return (float(self.current_amount) / float(self.target_amount)) * 100

    def __repr__(self):
        return f"<Goal {self.name} {self.percentage_achieved:.1f}%>"


class Receipt(Base):
    """Receipt image and OCR-extracted data."""

    __tablename__ = "receipts"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    transaction_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("transactions.id", ondelete="CASCADE")
    )
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    file_path = Column(String(255))
    file_size = Column(Float)
    mime_type = Column(String(50))
    extracted_data = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    # Indexes
    __table_args__ = (
        Index("idx_receipts_transaction_id", "transaction_id"),
        Index("idx_receipts_user_id", "user_id"),
    )

    # Relationships
    transaction = relationship("Transaction", back_populates="receipt")
    user = relationship("User", back_populates="receipts")

    def __repr__(self):
        return f"<Receipt {self.id}>"


class Notification(Base):
    """User notifications for alerts, goals, etc."""

    __tablename__ = "notifications"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    type = Column(SQLEnum(NotificationType), default=NotificationType.CUSTOM)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    related_entity_type = Column(String(50))
    related_entity_id = Column(PG_UUID(as_uuid=True))
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime)

    # Indexes
    __table_args__ = (
        Index("idx_notifications_user_read", "user_id", "is_read"),
        Index("idx_notifications_created_at", "created_at"),
    )

    # Relationships
    user = relationship("User", back_populates="notifications")

    def __repr__(self):
        return f"<Notification {self.type.value}>"


class AuditLog(Base):
    """Audit trail for user actions."""

    __tablename__ = "audit_log"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    entity_type = Column(String(50), nullable=False)
    entity_id = Column(PG_UUID(as_uuid=True))
    action = Column(String(50), nullable=False)
    # Agent API (Fase 1): who acted — legacy rows default to "user".
    actor_type = Column(String(16), nullable=False, default="user", server_default="user")
    api_key_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key = Column(String(200), nullable=True)
    old_values = Column(JSON)
    new_values = Column(JSON)
    ip_address = Column(String(45))
    user_agent = Column(String(500))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Indexes
    __table_args__ = (
        Index("idx_audit_log_user_created", "user_id", "created_at"),
        Index("idx_audit_log_entity", "entity_type", "entity_id"),
    )

    # Relationships
    user = relationship("User", back_populates="audit_log")

    def __repr__(self):
        return f"<AuditLog {self.entity_type} {self.action}>"


class OFInstitution(Base):
    """
    Open Finance sandbox institutions available for account linking.
    Seeded at startup from data/sandbox_institutions.json.
    """

    __tablename__ = "of_institutions"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    external_id = Column(String(50), unique=True, nullable=False)
    name = Column(String(200), nullable=False)
    logo_url = Column(Text)
    authorization_server_url = Column(Text, nullable=False)
    token_endpoint = Column(Text, nullable=False)
    accounts_endpoint = Column(Text, nullable=False)
    is_sandbox = Column(Boolean, default=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Relationships
    consents = relationship("OFConsent", back_populates="institution")
    linked_accounts = relationship("OFLinkedAccount", back_populates="institution")

    def __repr__(self):
        return f"<OFInstitution {self.name}>"


class ConsentStatus(str, Enum):
    """Status of an Open Finance consent request."""

    PENDING = "PENDING"
    AUTHORIZED = "AUTHORIZED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class OFConsent(Base):
    """
    Open Finance consent request tracking.
    Represents one OAuth2 authorization flow attempt.
    """

    __tablename__ = "of_consents"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    institution_id = Column(PG_UUID(as_uuid=True), ForeignKey("of_institutions.id"), nullable=False)
    external_consent_id = Column(String(200))
    status = Column(SQLEnum(ConsentStatus), default=ConsentStatus.PENDING, nullable=False)
    permissions = Column(JSON, default=list)
    state_token = Column(String(64), nullable=False)
    authorization_url = Column(Text, nullable=False)
    access_token_encrypted = Column(Text)
    refresh_token_encrypted = Column(Text)
    token_expires_at = Column(DateTime)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_of_consents_user_id", "user_id"),
        Index("idx_of_consents_state_token", "state_token"),
        Index("idx_of_consents_status", "status"),
    )

    # Relationships
    user = relationship("User")
    institution = relationship("OFInstitution", back_populates="consents")
    linked_account = relationship("OFLinkedAccount", back_populates="consent", uselist=False)

    def __repr__(self):
        return f"<OFConsent {self.status.value}>"


class OFLinkedAccount(Base):
    """
    Bank account linked via Open Finance consent flow.
    Created after a consent is authorized and accounts fetched.
    """

    __tablename__ = "of_linked_accounts"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    consent_id = Column(PG_UUID(as_uuid=True), ForeignKey("of_consents.id"), nullable=False)
    institution_id = Column(PG_UUID(as_uuid=True), ForeignKey("of_institutions.id"), nullable=False)
    external_account_id = Column(String(200), nullable=False)
    account_type = Column(String(50))
    account_number_last4 = Column(String(4))
    owner_name = Column(String(200))
    currency = Column(String(3), default="BRL")
    is_active = Column(Boolean, default=True)
    last_sync_at = Column(DateTime)

    # Sync state tracking — added in Story 2.2
    sync_status = Column(
        String(20), nullable=False, default=LinkedAccountSyncStatus.IDLE.value
    )
    last_sync_error = Column(Text, nullable=True)
    last_sync_attempt_at = Column(DateTime, nullable=True)

    # Real Open Finance aggregator (Pluggy) reconnect-safe identity
    provider = Column(String(20), nullable=False, default="sandbox")
    external_item_id = Column(String(200), nullable=True)
    account_fingerprint = Column(String(128), nullable=True)
    mony_account_id = Column(PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_of_linked_accounts_user_id", "user_id"),
        UniqueConstraint("user_id", "institution_id", "external_account_id", name="uq_of_linked_accounts"),
    )

    # Relationships
    user = relationship("User")
    consent = relationship("OFConsent", back_populates="linked_account")
    institution = relationship("OFInstitution", back_populates="linked_accounts")

    def __repr__(self):
        return f"<OFLinkedAccount {self.account_number_last4} ({self.account_type})>"


class OFSyncJob(Base):
    """
    Tracks an Open Finance transaction sync job (manual or scheduled).

    A single sync_id may fan out to multiple linked accounts; this table records
    the parent job. Per-account results are aggregated in `accounts_processed`,
    `transactions_inserted`, `transactions_skipped`, etc.
    """

    __tablename__ = "of_sync_jobs"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    linked_account_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("of_linked_accounts.id", ondelete="SET NULL"),
        nullable=True,
    )

    status = Column(String(20), nullable=False, default=SyncJobStatus.QUEUED.value)
    trigger = Column(String(20), nullable=False, default="manual")  # manual | scheduled | webhook

    accounts_queued = Column(Integer, default=0)
    accounts_processed = Column(Integer, default=0)
    transactions_inserted = Column(Integer, default=0)
    transactions_skipped = Column(Integer, default=0)
    error_message = Column(Text)

    started_at = Column(DateTime)
    finished_at = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_of_sync_jobs_user_id", "user_id"),
        Index("idx_of_sync_jobs_status", "status"),
    )

    def __repr__(self):
        return f"<OFSyncJob {self.id} {self.status}>"


class SubscriptionHistory(Base):
    """Track subscription plan changes for billing and analytics."""

    __tablename__ = "subscription_history"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)

    # Plan change details
    plan_from = Column(SQLEnum(UserPlan), nullable=False)
    plan_to = Column(SQLEnum(UserPlan), nullable=False)

    # Payment info
    amount_paid = Column(Numeric(15, 2))  # NULL if free tier
    currency = Column(String(3), default="BRL")
    payment_method = Column(String(50))  # credit_card, debit_card, pix, etc
    payment_status = Column(String(50), default="completed")  # completed, failed, pending

    # Subscription period
    started_at = Column(DateTime, nullable=False)
    expires_at = Column(DateTime)  # NULL for lifetime or active

    # Metadata
    billing_period = Column(String(20))  # monthly, yearly, lifetime
    auto_renew = Column(Boolean, default=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Indexes
    __table_args__ = (
        Index("idx_subscription_user_created", "user_id", "created_at"),
    )

    # Relationships
    user = relationship("User", back_populates="subscription_history")

    def __repr__(self):
        return f"<SubscriptionHistory {self.plan_from.value} → {self.plan_to.value}>"


class Budget(Base):
    """Monthly spending budget per category."""

    __tablename__ = "budgets"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category = Column(String(100), nullable=False)
    limit_amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="BRL")
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        CheckConstraint("limit_amount > 0", name="ck_budget_limit_positive"),
        UniqueConstraint("user_id", "category", name="uq_budget_user_category"),
        Index("ix_budgets_user_id", "user_id"),
    )

    user = relationship("User")

    def __repr__(self):
        return f"<Budget {self.category} {self.limit_amount}>"


class RecurringRule(Base):
    """Recurring income or fixed-expense rule with monthly generation tracking."""

    __tablename__ = "recurring_rules"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    type = Column(SQLEnum(TransactionType), nullable=False, default=TransactionType.EXPENSE)
    amount = Column(Numeric(15, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="BRL")
    description = Column(String(255), nullable=False)
    merchant_name = Column(String(255), nullable=True)
    category_name = Column(String(100), nullable=True)
    payment_method = Column(String(30), nullable=True)
    frequency = Column(String(20), nullable=False, default="monthly")  # monthly | weekly | yearly
    day_of_month = Column(Integer, nullable=False, default=5)
    is_active = Column(Boolean, nullable=False, default=True)
    auto_create = Column(Boolean, nullable=False, default=True)
    last_generated_month = Column(String(7), nullable=True)  # YYYY-MM
    source = Column(String(24), nullable=False, default="manual")
    detection_signature = Column(String(120), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_recurring_amount_positive"),
        CheckConstraint("day_of_month >= 1 AND day_of_month <= 31", name="ck_recurring_day_range"),
        Index("idx_recurring_rules_user_active", "user_id", "is_active"),
    )

    user = relationship("User")
    account = relationship("Account")

    def __repr__(self):
        return f"<RecurringRule {self.description} {self.amount} day={self.day_of_month}>"


class InvestmentAsset(Base):
    """User's investment asset holding (B3 stocks, FIIs, ETFs, BDRs, Fixed Income, Crypto)."""

    __tablename__ = "investment_assets"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    ticker = Column(String(24), nullable=False)
    name = Column(String(200), nullable=False)
    asset_class = Column(String(24), nullable=False, default="stock")  # stock | fii | etf | bdr | fixed_income | crypto
    sector = Column(String(100), nullable=True)
    broker = Column(String(100), nullable=True)
    currency = Column(String(3), nullable=False, default="BRL")
    quantity = Column(Numeric(18, 6), nullable=False, default=0)
    average_price = Column(Numeric(15, 4), nullable=False, default=0)
    # Total principal (amount originally invested) for the position, when the
    # provider reports it (Pluggy `amountOriginal`). For fixed income the
    # accrued income ("provento") is balance - principal; without it the
    # sync values the position at its current balance and the yield is
    # invisible (average_price tracks balance/unit, so cost == value).
    principal_amount = Column(Numeric(18, 2), nullable=True)
    indexer = Column(String(20), nullable=True)  # CDI | IPCA | PRE | SELIC
    indexer_rate = Column(Numeric(8, 4), nullable=True)
    maturity_date = Column(Date, nullable=True)
    external_id = Column(String(200), nullable=True)
    logo_url = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_inv_assets_user_ticker", "user_id", "ticker"),
        Index("idx_inv_assets_user_class", "user_id", "asset_class"),
    )

    user = relationship("User")
    trades = relationship("InvestmentTrade", back_populates="asset", cascade="all, delete-orphan")
    dividends = relationship("InvestmentDividend", back_populates="asset", cascade="all, delete-orphan")


class InvestmentTrade(Base):
    """Buy, sell, split, or bonus operation on an InvestmentAsset."""

    __tablename__ = "investment_trades"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    asset_id = Column(PG_UUID(as_uuid=True), ForeignKey("investment_assets.id", ondelete="CASCADE"), nullable=False)
    operation = Column(String(16), nullable=False, default="buy")  # buy | sell | split | bonus
    trade_date = Column(Date, nullable=False)
    quantity = Column(Numeric(18, 6), nullable=False)
    unit_price = Column(Numeric(15, 4), nullable=False, default=0)
    fees = Column(Numeric(12, 2), nullable=False, default=0)
    broker = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    dedup_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_inv_trades_asset_date", "asset_id", "trade_date"),
        Index("idx_inv_trades_user_dedup", "user_id", "dedup_hash"),
    )

    asset = relationship("InvestmentAsset", back_populates="trades")


class InvestmentDividend(Base):
    """Dividends, JCP, and FII yields received or provisioned."""

    __tablename__ = "investment_dividends"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    asset_id = Column(PG_UUID(as_uuid=True), ForeignKey("investment_assets.id", ondelete="CASCADE"), nullable=False)
    dividend_type = Column(String(24), nullable=False, default="dividend")  # dividend | jcp | fii_yield | amortization
    ex_date = Column(Date, nullable=True)
    payment_date = Column(Date, nullable=False)
    amount_per_share = Column(Numeric(15, 6), nullable=True)
    total_amount = Column(Numeric(15, 2), nullable=False)
    notes = Column(Text, nullable=True)
    dedup_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_inv_dividends_user_pay", "user_id", "payment_date"),
        Index("idx_inv_dividends_user_dedup", "user_id", "dedup_hash"),
    )

    asset = relationship("InvestmentAsset", back_populates="dividends")


class MarketQuoteCache(Base):
    """Shared B3/Market quote & fundamentals cache (15-min TTL)."""

    __tablename__ = "market_quotes_cache"

    ticker = Column(String(24), primary_key=True)
    name = Column(String(200), nullable=True)
    price = Column(Numeric(15, 4), nullable=False)
    previous_close = Column(Numeric(15, 4), nullable=True)
    change_pct = Column(Numeric(8, 4), nullable=True)
    dy_12m = Column(Numeric(8, 4), nullable=True)
    pe_ratio = Column(Numeric(10, 4), nullable=True)
    pvp_ratio = Column(Numeric(10, 4), nullable=True)
    sector = Column(String(100), nullable=True)
    logo_url = Column(Text, nullable=True)
    source = Column(String(32), nullable=False, default="yahoo")
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class CategoryRule(Base):
    """User-defined auto-categorization or internal-transfer detection rule."""

    __tablename__ = "category_rules"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    pattern = Column(String(120), nullable=False)  # case-insensitive keyword / substring
    match_field = Column(String(20), nullable=False, default="any")  # any | description | merchant
    action = Column(String(24), nullable=False, default="categorize")  # categorize | mark_transfer
    category_name = Column(String(100), nullable=True)
    priority = Column(Integer, nullable=False, default=100)
    is_active = Column(Boolean, nullable=False, default=True)
    matches_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("idx_category_rules_user_active", "user_id", "is_active", "priority"),
    )

    user = relationship("User")


class InvestmentSyncState(Base):
    """Per-user state of the automatic Pluggy investments sync.

    One row per user: drives the debounce window between automatic syncs
    (webhook bursts must not hammer Pluggy) and keeps the last outcome for
    diagnosis. The manual "Sync Corretoras" button ignores the window.
    """

    __tablename__ = "investment_sync_states"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    last_synced_at = Column(DateTime, nullable=True)
    last_status = Column(String(20), nullable=True)  # ok | error | debounced | no_items
    last_trigger = Column(String(20), nullable=True)  # webhook | cron | agent | manual | connect
    last_error = Column(Text, nullable=True)
    positions_synced = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = relationship("User")


class InvestmentTarget(Base):
    """User target allocation % per investment asset class (for smart rebalancing)."""

    __tablename__ = "investment_targets"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    asset_class = Column(String(24), nullable=False)  # stock | fii | etf | bdr | fixed_income | crypto
    target_pct = Column(Numeric(6, 2), nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "asset_class", name="uq_inv_targets_user_class"),
        Index("idx_inv_targets_user", "user_id"),
    )

    user = relationship("User")


class CreditCard(Base):
    """Dedicated credit card profile (limit, closing/due day, brand, linked account)."""

    __tablename__ = "credit_cards"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(100), nullable=False)
    brand = Column(String(30), nullable=False, default="mastercard")  # mastercard | visa | elo | amex | other
    last4 = Column(String(4), nullable=True)
    credit_limit = Column(Numeric(15, 2), nullable=False, default=0)
    closing_day = Column(Integer, nullable=False, default=10)
    due_day = Column(Integer, nullable=False, default=17)
    color = Column(String(24), nullable=False, default="#6366f1")
    is_active = Column(Boolean, nullable=False, default=True)
    user_edited = Column(Boolean, nullable=False, default=False)
    external_account_id = Column(String(200), nullable=True)
    pluggy_balance = Column(Numeric(15, 2), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        CheckConstraint("closing_day >= 1 AND closing_day <= 31", name="ck_cc_closing_day"),
        CheckConstraint("due_day >= 1 AND due_day <= 31", name="ck_cc_due_day"),
        Index("idx_credit_cards_user", "user_id", "is_active"),
    )

    user = relationship("User")
    account = relationship("Account")


class PushSubscription(Base):
    """Browser/PWA Web Push subscription (RFC 8291 VAPID endpoint + keys)."""

    __tablename__ = "push_subscriptions"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    endpoint = Column(Text, nullable=False)
    p256dh = Column(Text, nullable=False)
    auth = Column(Text, nullable=False)
    user_agent = Column(String(255), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    last_sent_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "endpoint", name="uq_push_sub_user_endpoint"),
        Index("idx_push_sub_user_active", "user_id", "is_active"),
    )

    user = relationship("User")


class AISuggestion(Base):
    """Proactive AI review suggestion (transactions, invoice month, self-transfer, cards, budgets, accounts/categories)."""

    __tablename__ = "ai_suggestions"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    suggestion_type = Column(String(40), nullable=False)  # tx_divergence | invoice_month | self_transfer | recurrence | budget_recommendation | card_inconsistency | account_audit | category_missing
    module = Column(String(24), nullable=False, default="transactions")  # transactions | cards | budgets | accounts | categories | recurring
    target_entity_type = Column(String(32), nullable=True)  # transaction | credit_card | account | budget | category
    target_entity_id = Column(PG_UUID(as_uuid=True), nullable=True)
    title = Column(String(200), nullable=False)
    reason = Column(Text, nullable=False)
    current_snapshot = Column(JSON, nullable=True)
    proposed_patch = Column(JSON, nullable=False)
    confidence = Column(Numeric(4, 2), nullable=False, default=0.85)
    status = Column(String(16), nullable=False, default="pending")  # pending | applied | dismissed
    dedup_key = Column(String(140), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    resolved_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "dedup_key", name="uq_ai_suggestions_user_dedup"),
        Index("idx_ai_suggestions_user_status", "user_id", "status", "module"),
    )

    user = relationship("User")


class Debt(Base):
    """Debts, loans, mortgages and financing obligations (EPIC-006 Story 6.6)."""

    __tablename__ = "debts"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    debt_type = Column(String(40), nullable=False, default="other")  # mortgage | vehicle | personal_loan | credit_card | consortium | student | other
    creditor = Column(String(255), nullable=True)
    original_amount = Column(Numeric(15, 2), nullable=False)
    current_balance = Column(Numeric(15, 2), nullable=False)
    interest_rate_monthly = Column(Numeric(8, 4), nullable=False, default=Decimal("0"))
    monthly_payment = Column(Numeric(15, 2), nullable=False, default=Decimal("0"))
    remaining_installments = Column(Integer, nullable=True)
    due_day = Column(Integer, nullable=False, default=10)
    amortization_system = Column(String(20), nullable=False, default="price")  # price | sac | other
    is_active = Column(Boolean, nullable=False, default=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_debts_user_active", "user_id", "is_active"),
    )

    user = relationship("User")


class OFPendingTransaction(Base):
    """Staging queue for Open Finance transactions awaiting explicit user approval (EPIC-007 Story 7.1)."""

    __tablename__ = "of_pending_transactions"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    linked_account_id = Column(PG_UUID(as_uuid=True), ForeignKey("of_linked_accounts.id", ondelete="SET NULL"), nullable=True)
    mony_account_id = Column(PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    external_id = Column(String(200), nullable=True)
    dedup_hash = Column(String(64), nullable=False)
    type = Column(SQLEnum(TransactionType), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="BRL")
    description = Column(String(255), nullable=False)
    merchant_name = Column(String(255), nullable=True)
    transaction_date = Column(Date, nullable=False)
    statement_month = Column(String(7), nullable=True)
    payment_method = Column(String(30), nullable=True)
    installment_number = Column(Integer, nullable=True)
    installment_total = Column(Integer, nullable=True)
    suggested_category_name = Column(String(100), nullable=True)
    origin_metadata = Column(JSON, nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending | approved | rejected
    approved_transaction_id = Column(PG_UUID(as_uuid=True), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "dedup_hash", name="uq_of_pending_user_dedup"),
        Index("idx_of_pending_user_status", "user_id", "status"),
    )

    user = relationship("User")
    mony_account = relationship("Account")


class OFCardBill(Base):
    """Credit-card bill (fatura) synced from the provider (Pluggy GET /bills).

    One row per (linked account, provider bill id). ``due_date`` is the
    bill's real due date as reported by the bank. ``window_start`` /
    ``window_end`` are the first/last purchase dates the provider tagged
    with this bill's id (``creditCardMetadata.billId``), expanded on every
    sync from the raw transaction feed — including transactions that the
    dedup engine skipped, so the window reflects the bank's own bill
    assignment even for purchases Mony already had from another source.

    The display-month resolver (utils/display_month) resolves a card
    purchase from the bill that owns it — by stored bill id, or by the
    purchase window — instead of a fixed closing-day profile, because
    real invoice closings move month to month (e.g. Bradesco Visa closed
    on the 27th in one cycle and the 29th in the next).
    """

    __tablename__ = "of_card_bills"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    linked_account_id = Column(PG_UUID(as_uuid=True), ForeignKey("of_linked_accounts.id", ondelete="CASCADE"), nullable=False)
    mony_account_id = Column(PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    external_bill_id = Column(String(200), nullable=False)
    due_date = Column(Date, nullable=True)
    total_amount = Column(Numeric(15, 2), nullable=True)
    minimum_payment_amount = Column(Numeric(15, 2), nullable=True)
    window_start = Column(Date, nullable=True)
    window_end = Column(Date, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("linked_account_id", "external_bill_id", name="uq_of_card_bills_linked_bill"),
        Index("idx_of_card_bills_user_account", "user_id", "mony_account_id"),
    )

    user = relationship("User")
    linked_account = relationship("OFLinkedAccount")
    mony_account = relationship("Account")

    def __repr__(self):
        return f"<OFCardBill {self.external_bill_id} due {self.due_date}>"


class ValuerWatchlistItem(Base):
    """User-monitored B3/BDR/ETF tickers with target ceiling price alerts (EPIC-012)."""

    __tablename__ = "valuer_watchlist"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    ticker = Column(String(24), nullable=False)
    name = Column(String(200), nullable=True)
    target_price = Column(Numeric(15, 4), nullable=False)
    notes = Column(Text, nullable=True)
    last_alerted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "ticker", name="uq_valuer_watchlist_user_ticker"),
        Index("idx_valuer_watchlist_user", "user_id"),
    )

    user = relationship("User")


class ApiKey(Base):
    """Personal API keys for Mony MCP Server, REST API & subscribable .ics Calendar feeds (EPIC-013)."""

    __tablename__ = "api_keys"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(120), nullable=False)
    key_prefix = Column(String(24), nullable=False)
    key_hash = Column(String(64), nullable=False, unique=True)
    scopes = Column(JSON, nullable=False, default=lambda: ["read", "mcp", "calendar_ics"])
    is_active = Column(Boolean, nullable=False, default=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (Index("idx_api_keys_user", "user_id"),)
    user = relationship("User")


class OutgoingWebhook(Base):
    """User-defined outgoing webhooks for Zapier, Make, n8n, Slack & Discord (EPIC-013)."""

    __tablename__ = "outgoing_webhooks"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(120), nullable=False)
    url = Column(String(500), nullable=False)
    secret = Column(String(120), nullable=False)
    events = Column(JSON, nullable=False, default=lambda: ["transaction.created", "budget.alert", "valuer.target_hit"])
    is_active = Column(Boolean, nullable=False, default=True)
    last_status_code = Column(Integer, nullable=True)
    last_triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (Index("idx_outgoing_webhooks_user", "user_id"),)
    user = relationship("User")


class IntegrationChannel(Base):
    """Connected messaging / inbound receipt channels: WhatsApp, Telegram, Email (EPIC-013)."""

    __tablename__ = "integration_channels"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(32), nullable=False)  # whatsapp | telegram | email_receipt
    identifier = Column(String(180), nullable=False)
    webhook_token = Column(String(80), nullable=False, unique=True)
    is_active = Column(Boolean, nullable=False, default=True)
    config = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "provider", name="uq_integration_channel_user_provider"),
        Index("idx_integration_channels_user", "user_id"),
    )
    user = relationship("User")


class SharedWorkspace(Base):
    """Couple / Family shared financial workspace (EPIC-014 — Optio / Despezzas / GranaZen style)."""

    __tablename__ = "shared_workspaces"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    owner_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(120), nullable=False)
    split_mode = Column(String(24), nullable=False, default="equal")  # equal | proportional
    invite_code = Column(String(32), nullable=False, unique=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    members = relationship("SharedMember", back_populates="workspace", cascade="all, delete-orphan")
    expenses = relationship("SharedExpense", back_populates="workspace", cascade="all, delete-orphan")


class SharedMember(Base):
    """Member of a Couple/Family workspace with role (owner/editor/viewer) and monthly income."""

    __tablename__ = "shared_members"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id = Column(PG_UUID(as_uuid=True), ForeignKey("shared_workspaces.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(PG_UUID(as_uuid=True), nullable=True)
    member_name = Column(String(120), nullable=False)
    member_email = Column(String(200), nullable=True)
    role = Column(String(24), nullable=False, default="editor")  # owner | editor | viewer
    monthly_income = Column(Numeric(15, 2), nullable=False, default=Decimal("0"))
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    workspace = relationship("SharedWorkspace", back_populates="members")


class SharedExpense(Base):
    """Shared household/couple expense with payer tracking and settlement flag."""

    __tablename__ = "shared_expenses"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id = Column(PG_UUID(as_uuid=True), ForeignKey("shared_workspaces.id", ondelete="CASCADE"), nullable=False)
    paid_by_member_id = Column(PG_UUID(as_uuid=True), ForeignKey("shared_members.id", ondelete="CASCADE"), nullable=False)
    description = Column(String(255), nullable=False)
    category = Column(String(100), nullable=False, default="Casa")
    amount = Column(Numeric(15, 2), nullable=False)
    expense_date = Column(Date, nullable=False, default=date.today)
    is_settled = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    workspace = relationship("SharedWorkspace", back_populates="expenses")


class ExpenseReport(Base):
    """Expensify-style expense reimbursement & mileage report (EPIC-014)."""

    __tablename__ = "expense_reports"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(180), nullable=False)
    client_or_company = Column(String(180), nullable=True)
    status = Column(String(24), nullable=False, default="draft")  # draft | submitted | reimbursed
    km_rate = Column(Numeric(8, 2), nullable=False, default=Decimal("1.50"))
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    items = relationship("ExpenseReportItem", back_populates="report", cascade="all, delete-orphan")


class ExpenseReportItem(Base):
    """Line item inside a reimbursement report (standard expense or mileage KM)."""

    __tablename__ = "expense_report_items"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    report_id = Column(PG_UUID(as_uuid=True), ForeignKey("expense_reports.id", ondelete="CASCADE"), nullable=False)
    description = Column(String(255), nullable=False)
    category = Column(String(100), nullable=False, default="Viagem")
    amount = Column(Numeric(15, 2), nullable=False)
    item_date = Column(Date, nullable=False, default=date.today)
    is_mileage = Column(Boolean, nullable=False, default=False)
    km_distance = Column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    receipt_url = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    report = relationship("ExpenseReport", back_populates="items")


class AgentOperation(Base):
    """Idempotency ledger for agent API writes (Fase 1).

    One row per (user_id, idempotency_key). A replay with the same payload
    hash returns the stored result; the same key with a different payload
    is a 409 conflict. Never stores credentials.
    """

    __tablename__ = "agent_operations"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    api_key_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key = Column(String(200), nullable=False)
    operation = Column(String(80), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="completed")  # completed | failed
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_agent_operations_user_key"),
        Index("idx_agent_operations_user_created", "user_id", "created_at"),
    )

    user = relationship("User")


class AgentProposal(Base):
    """A transaction proposed by the agent, awaiting explicit user approval.

    Propose-only by design (Fase 1): creating a proposal NEVER creates a
    Transaction, moves money, or pays anything. Approval happens in the
    app/UI (future phase) or manually by the user.
    """

    __tablename__ = "agent_proposals"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    user_id = Column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    api_key_id = Column(
        PG_UUID(as_uuid=True), ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    kind = Column(String(40), nullable=False, default="transaction")
    status = Column(String(24), nullable=False, default="pending")  # pending | approved | rejected
    payload = Column(JSON, nullable=False)
    source = Column(String(60), nullable=True)  # e.g. gmail_invoice, ofx_import, manual
    confidence = Column(Numeric(4, 2), nullable=True)
    dedup_hash = Column(String(64), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    __table_args__ = (
        Index("idx_agent_proposals_user_status", "user_id", "status"),
        Index("idx_agent_proposals_user_dedup", "user_id", "dedup_hash"),
    )

    user = relationship("User")
