import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.audit import AuditLog
    from app.models.auth_session import AuthSession
    from app.models.consent import ConsentRecord, FamilyAccess
    from app.models.patient_profile import PatientProfile


class User(Base):
    """Registered user account (patient, clinician, or authorized family member)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="patient", index=True)
    account_status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    patient_profile: Mapped[Optional["PatientProfile"]] = relationship(back_populates="user", uselist=False)
    auth_sessions: Mapped[list["AuthSession"]] = relationship(back_populates="user")
    granted_consents: Mapped[list["ConsentRecord"]] = relationship(back_populates="authorized_user")
    family_access_grants: Mapped[list["FamilyAccess"]] = relationship(back_populates="family_user")
    audit_logs: Mapped[list["AuditLog"]] = relationship(back_populates="actor_user")
