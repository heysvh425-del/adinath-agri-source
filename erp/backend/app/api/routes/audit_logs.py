"""Owner/admin read-only audit log search and detail routes."""

from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import String, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models.auth import User
from app.models.governance import AuditLog
from app.schemas.audit_log import AuditLogDetail, AuditLogListItem, AuditLogPage

router = APIRouter(prefix="/audit-logs", tags=["audit logs"])
_AUDIT_ADMIN = require_roles("owner", "admin")


def _item(log: AuditLog, actor_username: str | None, actor_name: str | None) -> AuditLogListItem:
    return AuditLogListItem(
        id=log.id,
        created_at=log.created_at,
        user_id=log.user_id,
        actor_username=actor_username,
        actor_name=actor_name,
        action=log.action,
        entity_type=log.entity_type,
        entity_id=log.entity_id,
        ip_address=log.ip_address,
        correlation_id=log.correlation_id,
    )


@router.get("", response_model=AuditLogPage, summary="Search the immutable audit trail")
def list_audit_logs(
    _user: Annotated[User, Depends(_AUDIT_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    action: str | None = Query(default=None, max_length=64),
    entity_type: str | None = Query(default=None, max_length=64),
    entity_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    actor: str | None = Query(default=None, max_length=120),
    correlation_id: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=120),
    from_date: date | None = None,
    to_date: date | None = None,
) -> AuditLogPage:
    if from_date and to_date and from_date > to_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="From date must be on or before To date.",
        )

    conditions = []
    if action and action.strip():
        conditions.append(AuditLog.action == action.strip().upper())
    if entity_type and entity_type.strip():
        conditions.append(AuditLog.entity_type == entity_type.strip())
    if entity_id:
        conditions.append(AuditLog.entity_id == entity_id)
    if user_id:
        conditions.append(AuditLog.user_id == user_id)
    if actor and actor.strip():
        pattern = f"%{actor.strip()}%"
        conditions.append(or_(User.username.ilike(pattern), User.full_name.ilike(pattern)))
    if correlation_id and correlation_id.strip():
        conditions.append(AuditLog.correlation_id == correlation_id.strip())
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        conditions.append(
            or_(
                AuditLog.action.ilike(pattern),
                AuditLog.entity_type.ilike(pattern),
                AuditLog.entity_id.cast(String).ilike(pattern),
                AuditLog.correlation_id.ilike(pattern),
                User.username.ilike(pattern),
                User.full_name.ilike(pattern),
            )
        )
    if from_date:
        conditions.append(
            AuditLog.created_at >= datetime.combine(from_date, time.min, tzinfo=timezone.utc)
        )
    if to_date:
        end_exclusive = datetime.combine(to_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
        conditions.append(AuditLog.created_at < end_exclusive)

    base = select(AuditLog).outerjoin(User, User.id == AuditLog.user_id).where(*conditions)
    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = db.execute(
        select(AuditLog, User.username, User.full_name)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return AuditLogPage(
        items=[_item(log, username, full_name) for log, username, full_name in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{log_id}", response_model=AuditLogDetail, summary="Read sanitized audit event details")
def read_audit_log(
    log_id: uuid.UUID,
    _user: Annotated[User, Depends(_AUDIT_ADMIN)],
    db: Annotated[Session, Depends(get_db)],
) -> AuditLogDetail:
    row = db.execute(
        select(AuditLog, User.username, User.full_name)
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(AuditLog.id == log_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Audit event not found.")
    log, username, full_name = row
    return AuditLogDetail(
        **_item(log, username, full_name).model_dump(),
        before_data=log.before_data,
        after_data=log.after_data,
    )
