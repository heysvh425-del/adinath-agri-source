"""Admin-only outbound notification provider, template, and delivery APIs."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.core.config import get_settings
from app.db.session import get_db
from app.models.auth import User
from app.models.governance import NotificationDelivery, NotificationDeliveryAttempt, NotificationTemplate
from app.schemas.notifications import (
    NotificationAttemptResponse,
    NotificationDeliverySummary,
    NotificationSendRequest,
    NotificationTemplateResponse,
    NotificationTemplateUpdate,
)
from app.services.notifications import (
    delivery_summary,
    list_delivery_summaries,
    provider_readiness,
    queue_delivery,
    test_provider_connection,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])
_ADMIN = require_roles("owner", "admin")


@router.get("/providers")
def get_provider_status(
    _user: Annotated[User, Depends(_ADMIN)],
) -> dict[str, object]:
    """Provider readiness without exposing configured credential values."""
    return provider_readiness()


@router.post("/providers/{channel}/test")
def test_provider(
    channel: str,
    _user: Annotated[User, Depends(_ADMIN)],
) -> dict[str, object]:
    """Test provider connection/authentication without sending a message."""
    normalized = channel.strip().upper()
    if normalized not in {"EMAIL", "SMS"}:
        raise HTTPException(status_code=422, detail="Channel must be EMAIL or SMS.")
    succeeded, detail = test_provider_connection(normalized, get_settings())
    return {"channel": normalized, "succeeded": succeeded, "detail": detail, "message_sent": False}


@router.get("/templates", response_model=list[NotificationTemplateResponse])
def list_templates(
    _user: Annotated[User, Depends(_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
) -> list[NotificationTemplate]:
    return list(db.scalars(select(NotificationTemplate).order_by(NotificationTemplate.event_type, NotificationTemplate.channel)))


@router.put("/templates/{template_key}", response_model=NotificationTemplateResponse)
def update_template(
    template_key: str,
    payload: NotificationTemplateUpdate,
    _user: Annotated[User, Depends(_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationTemplate:
    row = db.scalar(select(NotificationTemplate).where(NotificationTemplate.template_key == template_key))
    if row is None:
        raise HTTPException(status_code=404, detail="Notification template not found.")
    if row.channel == "SMS" and len(payload.body) > 1600:
        raise HTTPException(status_code=422, detail="SMS template body cannot exceed 1600 characters.")
    row.name = payload.name
    row.subject = payload.subject.strip() if payload.subject and payload.subject.strip() else None
    row.body = payload.body
    row.is_active = payload.is_active
    db.commit()
    db.refresh(row)
    return row


@router.post("/send", status_code=status.HTTP_202_ACCEPTED, response_model=NotificationDeliverySummary)
def queue_notification(
    payload: NotificationSendRequest,
    _user: Annotated[User, Depends(_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    try:
        delivery = queue_delivery(
            db,
            template_key=payload.template_key,
            recipient=payload.recipient,
            context=payload.context,
            idempotency_key=payload.idempotency_key,
        )
        db.commit()
        db.refresh(delivery)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return delivery_summary(delivery)


@router.get("/deliveries", response_model=list[NotificationDeliverySummary])
def list_deliveries(
    _user: Annotated[User, Depends(_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
    limit: int = Query(default=100, ge=1, le=200),
) -> list[dict[str, object]]:
    return list_delivery_summaries(db, limit=limit)


@router.get("/deliveries/{delivery_id}/attempts", response_model=list[NotificationAttemptResponse])
def list_delivery_attempts(
    delivery_id: uuid.UUID,
    _user: Annotated[User, Depends(_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
) -> list[NotificationDeliveryAttempt]:
    delivery = db.get(NotificationDelivery, delivery_id)
    if delivery is None:
        raise HTTPException(status_code=404, detail="Notification delivery not found.")
    return list(db.scalars(
        select(NotificationDeliveryAttempt)
        .where(NotificationDeliveryAttempt.delivery_id == delivery_id)
        .order_by(NotificationDeliveryAttempt.attempt_number)
    ))


@router.post("/deliveries/{delivery_id}/retry", response_model=NotificationDeliverySummary)
def retry_delivery(
    delivery_id: uuid.UUID,
    _user: Annotated[User, Depends(_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, object]:
    row = db.scalar(select(NotificationDelivery).where(NotificationDelivery.id == delivery_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Notification delivery not found.")
    if row.status not in {"BLOCKED", "FAILED"}:
        raise HTTPException(status_code=409, detail="Only blocked or failed deliveries can be retried.")
    extra_attempts = max(1, min(get_settings().NOTIFICATION_RETRY_MAX_ATTEMPTS, 10))
    row.max_attempts = max(row.max_attempts, row.attempts + extra_attempts)
    row.status = "PENDING"
    row.next_attempt_at = None
    row.last_error_code = None
    row.last_error_summary = None
    db.commit()
    return delivery_summary(row)
