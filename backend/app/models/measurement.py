import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.patient_profile import PatientProfile
    from app.models.report import Report


class Measurement(Base):
    """Structured clinical test measurement linked to both patient profile and source report."""

    __tablename__ = "measurements"
    __table_args__ = (
        Index("ix_measurements_patient_test_measured", "patient_id", "test_name", "measured_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    test_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    numerical_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    original_value_text: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reference_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_max: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reference_range_text: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    measured_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), index=True, nullable=True
    )
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extraction_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    needs_manual_confirmation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    patient_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, index=True
    )
    confirmation_notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    patient: Mapped["PatientProfile"] = relationship(back_populates="measurements")
    report: Mapped["Report"] = relationship(back_populates="measurements")
