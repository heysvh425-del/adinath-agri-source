"""Add outbound notification templates and provider delivery history.

Revision ID: 5c89df77ab12
Revises: aa48d3c41d9f
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "5c89df77ab12"
down_revision: Union[str, Sequence[str], None] = "aa48d3c41d9f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing profile rows are deliberately not rewritten. NOT VALID preserves
    # legacy data while enforcing prefix consistency on future inserts/updates.
    op.execute(
        "ALTER TABLE shop_settings ADD CONSTRAINT ck_shop_settings_gstin_state_match "
        "CHECK (gstin IS NULL OR state_code IS NULL OR left(gstin, 2) = state_code) NOT VALID"
    )
    op.execute(
        "ALTER TABLE customers ADD CONSTRAINT ck_customers_gstin_state_match "
        "CHECK (gstin IS NULL OR state_code IS NULL OR left(gstin, 2) = state_code) NOT VALID"
    )
    op.create_table(
        "notification_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("template_key", sa.String(80), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("subject", sa.String(200), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.CheckConstraint("channel IN ('EMAIL', 'SMS')", name="ck_notification_templates_valid_channel"),
        sa.CheckConstraint(
            "event_type IN ('BUSINESS', 'PAYMENT_REMINDER', 'LOW_STOCK_ALERT', 'EXPIRY_REMINDER')",
            name="ck_notification_templates_valid_event_type",
        ),
        sa.UniqueConstraint("template_key", name="uq_notification_templates_key"),
    )
    op.create_table(
        "notification_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("template_key", sa.String(80), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("provider", sa.String(24), server_default=sa.text("'none'"), nullable=False),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("subject", sa.String(200), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("idempotency_key", sa.String(180), nullable=False),
        sa.Column("status", sa.String(16), server_default=sa.text("'PENDING'"), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("max_attempts", sa.Integer(), server_default=sa.text("5"), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_message_id", sa.String(80), nullable=True),
        sa.Column("provider_status", sa.String(32), nullable=True),
        sa.Column("last_error_code", sa.String(48), nullable=True),
        sa.Column("last_error_summary", sa.String(160), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("channel IN ('EMAIL', 'SMS')", name="ck_notification_deliveries_valid_channel"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'SENDING', 'RETRY', 'ACCEPTED', 'DELIVERED', 'FAILED', 'BLOCKED')",
            name="ck_notification_deliveries_valid_status",
        ),
        sa.CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="ck_notification_deliveries_valid_attempt_count"),
        sa.UniqueConstraint("idempotency_key", name="uq_notification_deliveries_idempotency"),
    )
    op.create_index("ix_notification_deliveries_due", "notification_deliveries", ["status", "next_attempt_at", "created_at"])
    op.create_index("ix_notification_deliveries_provider_id", "notification_deliveries", ["provider", "provider_message_id"])
    op.create_table(
        "notification_delivery_attempts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("delivery_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("error_code", sa.String(48), nullable=True),
        sa.Column("provider_status", sa.String(32), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["delivery_id"], ["notification_deliveries.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("delivery_id", "attempt_number", name="uq_notification_attempt_number"),
    )
    op.create_index("ix_notification_attempts_delivery", "notification_delivery_attempts", ["delivery_id", "created_at"])

    templates = sa.table(
        "notification_templates",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("template_key", sa.String()),
        sa.column("name", sa.String()),
        sa.column("event_type", sa.String()),
        sa.column("channel", sa.String()),
        sa.column("subject", sa.String()),
        sa.column("body", sa.Text()),
        sa.column("is_active", sa.Boolean()),
    )
    from uuid import uuid4
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    seeds = [
        ("payment_reminder_email", "Payment reminder email", "PAYMENT_REMINDER", "EMAIL", "Payment due: {invoice_number}", "Hello {customer_name}, invoice {invoice_number} has an outstanding balance of {amount_due}. Due date: {due_date}. Please contact {shop_name} for payment details."),
        ("payment_reminder_sms", "Payment reminder SMS", "PAYMENT_REMINDER", "SMS", None, "{shop_name}: invoice {invoice_number} has an outstanding balance of {amount_due}, due {due_date}. Please contact us for payment details."),
        ("low_stock_email", "Low stock email", "LOW_STOCK_ALERT", "EMAIL", "Low stock: {product_name}", "Stock for {product_name} (SKU {sku}) is {quantity} {unit}; configured minimum is {minimum}."),
        ("low_stock_sms", "Low stock SMS", "LOW_STOCK_ALERT", "SMS", None, "Low stock: {product_name} ({sku}) at {quantity} {unit}; minimum {minimum}."),
        ("expiry_reminder_email", "Expiry reminder email", "EXPIRY_REMINDER", "EMAIL", "Expiry approaching: {product_name}", "Batch {batch_number} of {product_name} has {quantity} {unit} on hand and expires on {expiry_date}."),
        ("expiry_reminder_sms", "Expiry reminder SMS", "EXPIRY_REMINDER", "SMS", None, "Expiry alert: batch {batch_number} of {product_name} expires {expiry_date}; {quantity} {unit} on hand."),
        ("business_email", "Business notification email", "BUSINESS", "EMAIL", "{title}", "{message}"),
        ("business_sms", "Business notification SMS", "BUSINESS", "SMS", None, "{message}"),
    ]
    op.bulk_insert(templates, [
        {"id": uuid4(), "created_at": now, "updated_at": now, "template_key": key, "name": name,
         "event_type": event, "channel": channel, "subject": subject, "body": body, "is_active": True}
        for key, name, event, channel, subject, body in seeds
    ])


def downgrade() -> None:
    op.drop_index("ix_notification_attempts_delivery", table_name="notification_delivery_attempts")
    op.drop_table("notification_delivery_attempts")
    op.drop_index("ix_notification_deliveries_provider_id", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_due", table_name="notification_deliveries")
    op.drop_table("notification_deliveries")
    op.drop_table("notification_templates")
    op.execute("ALTER TABLE customers DROP CONSTRAINT ck_customers_gstin_state_match")
    op.execute("ALTER TABLE shop_settings DROP CONSTRAINT ck_shop_settings_gstin_state_match")
