"""API schemas for notification provider administration and deliveries."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NotificationTemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    template_key: str
    name: str
    event_type: str
    channel: str
    subject: str | None
    body: str
    is_active: bool
    updated_at: datetime


class NotificationTemplateUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    is_active: bool = True

    @field_validator("name", "body")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Value cannot be blank.")
        return cleaned


class NotificationSendRequest(BaseModel):
    template_key: str = Field(min_length=1, max_length=80)
    recipient: str = Field(min_length=3, max_length=320)
    context: dict[str, Any] = Field(default_factory=dict, max_length=30)
    idempotency_key: str = Field(min_length=1, max_length=180)

    @field_validator("idempotency_key", "template_key")
    @classmethod
    def normalize_key(cls, value: str) -> str:
        return value.strip()


class NotificationDeliverySummary(BaseModel):
    id: uuid.UUID
    template_key: str
    event_type: str
    channel: str
    provider: str
    recipient_masked: str
    status: str
    attempts: int
    provider_status: str | None
    last_error_code: str | None
    last_error_summary: str | None
    created_at: datetime
    accepted_at: datetime | None
    delivered_at: datetime | None


class NotificationAttemptResponse(BaseModel):
    id: uuid.UUID
    attempt_number: int
    provider: str
    status: str
    error_code: str | None
    provider_status: str | None
    duration_ms: int | None
    created_at: datetime
