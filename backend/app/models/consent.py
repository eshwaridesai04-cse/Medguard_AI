import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.patient_profile import PatientProfile
    from app.models.report import Report
    from app.models.user import User


class ConsentRecord(Base):
    """Patient-controlled authorization granting scoped access to another user."""

    __tablename__ = "consent_records"
    __table_args__ = (
        Index("ix_consent_records_patient_authorized", "patient_id", "authorized_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    authorized_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    purpose: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    access_scope: Mapped[str] = mapped_column(String(64), nullable=False, default="read_reports")
    permitted_actions: Mapped[str] = mapped_column(String(64), nullable=False, default="read")
    relationship_label: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    target_report_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="RESTRICT"),
        index=True,
        nullable=True,
    )
    granted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    patient: Mapped["PatientProfile"] = relationship(back_populates="consents")
    authorized_user: Mapped["User"] = relationship(back_populates="granted_consents")
    target_report: Mapped[Optional["Report"]] = relationship()
    family_access: Mapped[Optional["FamilyAccess"]] = relationship(
        back_populates="consent", uselist=False
    )


class FamilyAccess(Base):
    """Consent-backed family member access mapping for a patient."""

    __tablename__ = "family_access"
    __table_args__ = (Index("ix_family_access_patient_user", "patient_id", "family_user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    family_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    consent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("consent_records.id", ondelete="RESTRICT"),
        unique=True,
        index=True,
        nullable=False,
    )
    access_status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)

    patient: Mapped["PatientProfile"] = relationship(back_populates="family_accesses")
    family_user: Mapped["User"] = relationship(back_populates="family_access_grants")
    consent: Mapped["ConsentRecord"] = relationship(back_populates="family_access")
