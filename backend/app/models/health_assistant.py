import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.patient_profile import PatientProfile


class HealthConversation(Base):
    """
    Patient-owned health assistant conversation metadata.
    Actual message contents live encrypted at rest in PRIVATE_STORAGE_DIR.
    """

    __tablename__ = "health_conversations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    topic_label: Mapped[str] = mapped_column(String(64), nullable=False, default="general_wellness")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    patient: Mapped["PatientProfile"] = relationship()
    messages: Mapped[list["HealthMessage"]] = relationship(
        back_populates="conversation", order_by="HealthMessage.created_at.asc()"
    )


class HealthMessage(Base):
    """
    Encrypted message entry inside a HealthConversation.
    Stores only metadata & AES-256-GCM parameters in PostgreSQL (never plaintext text).
    """

    __tablename__ = "health_messages"
    __table_args__ = (
        Index("ix_health_messages_conv_created", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("health_conversations.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    sender_role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    intent: Mapped[str] = mapped_column(String(64), nullable=False, default="general")
    detected_topic: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_emergency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    used_personal_context: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    safety_check_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    encryption_nonce: Mapped[str] = mapped_column(String(64), nullable=False)
    encryption_tag: Mapped[str] = mapped_column(String(64), nullable=False)
    content_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    conversation: Mapped["HealthConversation"] = relationship(back_populates="messages")
    patient: Mapped["PatientProfile"] = relationship()
