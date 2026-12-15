"""Admin-facing audit log response schemas."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict


class AuditLogListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    user_id: uuid.UUID | None
    actor_username: str | None
    actor_name: str | None
    action: str
    entity_type: str
    entity_id: uuid.UUID
    ip_address: str | None
    correlation_id: str | None


class AuditLogDetail(AuditLogListItem):
    before_data: dict[str, Any] | None
    after_data: dict[str, Any] | None


class AuditLogPage(BaseModel):
    items: list[AuditLogListItem]
    total: int
    page: int
    page_size: int
