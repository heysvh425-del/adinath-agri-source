"""One-shot notification worker intended for a protected OS/container scheduler.

Run from the backend directory with ``python -m app.services.notification_worker``.
Schedule it at the desired cadence only after provider credentials and recipients
have been configured in the server-side environment or secret manager.
"""

import json

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import SessionLocal
from app.services.notifications import (
    enqueue_scheduled_notifications,
    process_pending_deliveries,
    sync_twilio_delivery_status,
)

logger = get_logger("notification_worker")


def run_once() -> dict[str, object]:
    settings = get_settings()
    with SessionLocal() as db:
        scheduled = enqueue_scheduled_notifications(db, settings=settings)
        statuses_synced = sync_twilio_delivery_status(db, settings=settings)
        delivery_results = process_pending_deliveries(db, settings=settings)
    return {
        "scheduled": scheduled,
        "twilio_status_updates": statuses_synced,
        "delivery_results": delivery_results,
    }


def main() -> None:
    configure_logging("INFO")
    try:
        result = run_once()
    except Exception as exc:
        # Log only exception type: database or provider exceptions may contain
        # connection details, recipient addresses, or other sensitive data.
        logger.error(
            "notification_worker_failed",
            extra={"extra_fields": {"error_type": type(exc).__name__}},
        )
        raise SystemExit(1) from None
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
