"""Imported GSTN GSTR-2B statements and their source document rows."""

from datetime import date
from decimal import Decimal
import uuid

from sqlalchemy import Date, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import CreatedAtMixin, UUIDPrimaryKeyMixin


class Gstr2BImport(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    __tablename__ = "gstr2b_imports"
    __table_args__ = (
        UniqueConstraint("tax_period", "file_sha256", name="uq_gstr2b_period_file_hash"),
        Index("ix_gstr2b_import_period_created", "tax_period", "created_at"),
    )

    tax_period: Mapped[str] = mapped_column(String(6), nullable=False)
    recipient_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_format: Mapped[str] = mapped_column(String(12), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    imported_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    records = relationship(
        "Gstr2BRecord", back_populates="statement", order_by="Gstr2BRecord.row_number.asc()", lazy="selectin"
    )


class Gstr2BRecord(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "gstr2b_records"
    __table_args__ = (
        UniqueConstraint("import_id", "row_number", name="uq_gstr2b_record_row"),
        Index("ix_gstr2b_record_match", "supplier_gstin", "document_number", "document_date"),
    )

    import_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gstr2b_imports.id", ondelete="CASCADE"), nullable=False
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    section: Mapped[str] = mapped_column(String(24), nullable=False)
    supplier_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    supplier_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    document_type: Mapped[str] = mapped_column(String(24), nullable=False, default="INVOICE", server_default=text("'INVOICE'"))
    document_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    document_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    invoice_value: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00"))
    taxable_value: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00"))
    cgst: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00"))
    sgst: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00"))
    igst: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00"))
    cess: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00"))
    itc_available: Mapped[bool | None] = mapped_column(nullable=True)
    raw_record: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))

    statement = relationship("Gstr2BImport", back_populates="records")
