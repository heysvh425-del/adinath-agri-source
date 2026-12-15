"""Outbound notification templates, durable delivery queue, and attempt history."""

from datetime import datetime
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class NotificationTemplate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Editable plain-text template; context interpolation never evaluates code."""

    __tablename__ = "notification_templates"
    __table_args__ = (
        CheckConstraint("channel IN ('EMAIL', 'SMS')", name="valid_channel"),
        CheckConstraint(
            "event_type IN ('BUSINESS', 'PAYMENT_REMINDER', 'LOW_STOCK_ALERT', 'EXPIRY_REMINDER')",
            name="valid_event_type",
        ),
        UniqueConstraint("template_key", name="uq_notification_templates_key"),
    )

    template_key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(8), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))


class NotificationDelivery(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A private delivery request and its current provider lifecycle state."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint("channel IN ('EMAIL', 'SMS')", name="valid_channel"),
        CheckConstraint(
            "status IN ('PENDING', 'SENDING', 'RETRY', 'ACCEPTED', 'DELIVERED', 'FAILED', 'BLOCKED')",
            name="valid_status",
        ),
        CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="valid_attempt_count"),
        UniqueConstraint("idempotency_key", name="uq_notification_deliveries_idempotency"),
        Index("ix_notification_deliveries_due", "status", "next_attempt_at", "created_at"),
        Index("ix_notification_deliveries_provider_id", "provider", "provider_message_id"),
    )

    template_key: Mapped[str] = mapped_column(String(80), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(8), nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="none", server_default=text("'none'"))
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    idempotency_key: Mapped[str] = mapped_column(String(180), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING", server_default=text("'PENDING'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5, server_default=text("5"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    provider_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    last_error_summary: Mapped[str | None] = mapped_column(String(160), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NotificationDeliveryAttempt(UUIDPrimaryKeyMixin, Base):
    """Sanitized provider attempt audit; never records credentials or message content."""

    __tablename__ = "notification_delivery_attempts"
    __table_args__ = (
        UniqueConstraint("delivery_id", "attempt_number", name="uq_notification_attempt_number"),
        Index("ix_notification_attempts_delivery", "delivery_id", "created_at"),
    )

    delivery_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notification_deliveries.id", ondelete="CASCADE"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    provider_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
