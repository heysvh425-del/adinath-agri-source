"""Database backup catalog. Backup payloads remain in a private server directory."""

from datetime import datetime
import uuid

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class DatabaseBackup(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Metadata for a full PostgreSQL custom-format backup and recovery operation."""

    __tablename__ = "database_backups"
    __table_args__ = (
        CheckConstraint("kind IN ('MANUAL', 'SCHEDULED', 'SAFETY')", name="valid_kind"),
        CheckConstraint(
            "status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'VALIDATING', 'VALIDATED', 'RESTORING', 'RESTORED', 'RESTORE_FAILED')",
            name="valid_status",
        ),
        CheckConstraint("file_size_bytes IS NULL OR file_size_bytes >= 0", name="valid_file_size"),
        Index(None, "started_at"),
        Index(None, "status"),
    )

    filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="RUNNING", server_default=text("'RUNNING'"))
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    database_name: Mapped[str] = mapped_column(String(128), nullable=False)
    server_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    schema_revision: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pg_dump_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_operation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_operation_result: Mapped[str | None] = mapped_column(String(24), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    @validates("kind", "status")
    def _normalize_codes(self, _key: str, value: str) -> str:
        return value.strip().upper()
