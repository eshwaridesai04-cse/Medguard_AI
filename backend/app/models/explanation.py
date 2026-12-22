import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.patient_profile import PatientProfile
    from app.models.report import Report


class ReportExplanation(Base):
    """
    Provenance metadata for multilingual patient-friendly report explanations.
    Stores only metadata & source measurement IDs (never duplicates sensitive medical values).
    """

    __tablename__ = "report_explanations"
    __table_args__ = (
        UniqueConstraint("report_id", "language", name="uq_report_explanations_report_lang"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    language: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    explanation_version: Mapped[str] = mapped_column(String(32), nullable=False)
    knowledge_base_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_measurement_ids_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    report_category: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    report_subtype: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    examination_date_text: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    explanation_storage_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    explanation_nonce: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    explanation_tag: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    explanation_checksum: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    report: Mapped["Report"] = relationship()
    patient: Mapped["PatientProfile"] = relationship()
