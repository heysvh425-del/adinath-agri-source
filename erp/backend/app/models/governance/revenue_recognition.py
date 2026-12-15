"""Append-only proposal and approval history for CA-confirmed revenue timing."""

from datetime import date, datetime
import uuid

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class RevenueRecognitionPolicyChange(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Proposed or approved effective-dated policy; approval records CA reference."""

    __tablename__ = "revenue_recognition_policy_changes"
    __table_args__ = (
        CheckConstraint("policy IN ('INVOICE_DATE', 'DELIVERY_DATE')", name="valid_policy"),
        CheckConstraint("status IN ('PENDING', 'APPROVED', 'CANCELLED')", name="valid_status"),
        CheckConstraint(
            "(status = 'APPROVED' AND approved_at IS NOT NULL AND approved_by_user_id IS NOT NULL AND ca_confirmation_reference IS NOT NULL) OR status <> 'APPROVED'",
            name="approval_has_ca_reference",
        ),
        Index(
            "uq_revenue_recognition_one_pending",
            "status",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
        Index("ix_revenue_recognition_effective", "status", "effective_date"),
    )

    policy: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    proposed_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ca_confirmation_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    proposal_note: Mapped[str | None] = mapped_column(Text, nullable=True)
