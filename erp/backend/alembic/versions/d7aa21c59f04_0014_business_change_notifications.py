"""Publish a generic notification after a committed business audit event.

Revision ID: d7aa21c59f04
Revises: b013e6e859a1
Create Date: 2026-12-12
"""

from typing import Sequence, Union

from alembic import op


revision: str = "d7aa21c59f04"
down_revision: Union[str, Sequence[str], None] = "b013e6e859a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION notify_adinath_erp_business_change()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF upper(coalesce(NEW.entity_type, '')) IN (
                'USER', 'USERS', 'AUTH', 'AUTHENTICATION', 'SESSION', 'AUTH_SESSION',
                'REFRESH_TOKEN', 'REFRESH_TOKENS'
            ) OR upper(coalesce(NEW.action, '')) ~ '^(AUTH|SESSION|LOGIN|LOGOUT|REFRESH)(_|-|$)' THEN
                RETURN NEW;
            END IF;

            PERFORM pg_notify(
                'adinath_erp_business_changes',
                '{"type":"business_data_changed"}'
            );
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_business_change_notify
        AFTER INSERT ON audit_logs
        FOR EACH ROW
        EXECUTE FUNCTION notify_adinath_erp_business_change();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_business_change_notify ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS notify_adinath_erp_business_change()")
