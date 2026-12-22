from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


class MedicalReport(Base):
    """Encrypted medical report metadata, verification result, and references."""

    __tablename__ = "medical_reports"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    original_filename = Column(String(255), nullable=False)
    mime_type = Column(String(128), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)

    sha256_hash = Column(String(64), nullable=False, index=True)
    text_hash = Column(String(64), nullable=True, index=True)

    # AES-256-GCM envelope encryption fields
    encrypted_blob_path = Column(String(512), nullable=False)
    encrypted_dek = Column(Text, nullable=False)
    file_nonce = Column(String(64), nullable=False)
    encrypted_ocr_text = Column(Text, nullable=False)
    ocr_nonce = Column(String(64), nullable=False)

    ocr_engine = Column(String(64), nullable=False)
    ocr_confidence = Column(Float, nullable=False, default=0.0)

    lab_name = Column(String(255), nullable=True)
    report_date = Column(String(32), nullable=True)  # ISO YYYY-MM-DD
    patient_name_on_report = Column(String(255), nullable=True)
    report_category = Column(String(64), nullable=False, default="General Lab")
    record_code = Column(String(128), nullable=True, index=True)
    is_synthetic = Column(Boolean, nullable=False, default=False)

    verification_status = Column(String(64), nullable=False)
    verification_summary = Column(Text, nullable=False)
    verification_details_json = Column(Text, nullable=False, default="{}")
    trust_score = Column(Float, nullable=False, default=0.0)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)

    parameters = relationship("ExtractedParameter", back_populates="report", cascade="all, delete-orphan")


class ExtractedParameter(Base):
    """Structured medical parameter extracted from an OCR report."""

    __tablename__ = "extracted_parameters"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("medical_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    patient_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    parameter_code = Column(String(64), nullable=False, index=True)
    parameter_name = Column(String(128), nullable=False)
    value_numeric = Column(Float, nullable=True)
    value_text = Column(String(64), nullable=False)
    unit = Column(String(64), nullable=True)
    ref_low = Column(Float, nullable=True)
    ref_high = Column(Float, nullable=True)
    status = Column(String(32), nullable=False, default="unknown")  # normal | low | high | unknown
    measured_at = Column(String(32), nullable=False)  # ISO YYYY-MM-DD
    confidence = Column(Float, nullable=False, default=0.0)

    report = relationship("MedicalReport", back_populates="parameters")


class TrustedLabRecord(Base):
    """Authoritative reference record from a participating lab/issuer for cross-verification."""

    __tablename__ = "trusted_lab_records"

    id = Column(Integer, primary_key=True, index=True)
    record_code = Column(String(128), unique=True, index=True, nullable=False)
    lab_name = Column(String(255), nullable=False)
    patient_name = Column(String(255), nullable=False)
    report_date = Column(String(32), nullable=False)
    canonical_sha256 = Column(String(64), nullable=True)
    parameters_json = Column(Text, nullable=False)
    is_synthetic = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
