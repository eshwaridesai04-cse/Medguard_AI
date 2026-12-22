import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.measurement import Measurement
    from app.models.patient_profile import PatientProfile
    from app.models.verification import VerificationResult


class Report(Base):
    """Uploaded medical report metadata and private storage reference (supports soft deletion)."""

    __tablename__ = "reports"
    __table_args__ = (Index("ix_reports_patient_checksum", "patient_id", "file_checksum"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    file_checksum: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    encryption_algorithm: Mapped[str] = mapped_column(
        String(32), nullable=False, default="AES-256-GCM"
    )
    encryption_nonce: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    encryption_tag: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    processing_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="uploaded", index=True
    )
    verification_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="pending_verification", index=True
    )
    report_category: Mapped[str] = mapped_column(
        String(48), nullable=False, default="unknown", index=True
    )
    report_subtype: Mapped[str] = mapped_column(
        String(64), nullable=False, default="unknown", index=True
    )
    classification_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    classification_method: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    classification_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    report_date_text: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    patient: Mapped["PatientProfile"] = relationship(back_populates="reports")
    extractions: Mapped[list["ReportExtraction"]] = relationship(back_populates="report")
    measurements: Mapped[list["Measurement"]] = relationship(back_populates="report")
    verification_result: Mapped[Optional["VerificationResult"]] = relationship(
        back_populates="report", uselist=False
    )


class ReportExtraction(Base):
    """OCR extraction job metadata; raw extracted text lives in private storage, not DB fields."""

    __tablename__ = "report_extractions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    extracted_text_storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    extracted_text_nonce: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    extracted_text_tag: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    extracted_text_checksum: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    extraction_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", index=True
    )
    ocr_engine: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    average_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    extraction_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    report: Mapped["Report"] = relationship(back_populates="extractions")
