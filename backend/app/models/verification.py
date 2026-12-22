import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.patient_profile import PatientProfile
    from app.models.report import Report
    from app.models.user import User


class VerificationRuleVersion(Base):
    """Versioned manifest of deterministic verification rules."""

    __tablename__ = "verification_rule_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_tag: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    rules_manifest_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DocumentFingerprint(Base):
    """Cryptographic SHA-256 and perceptual dHash fingerprints for duplicate/similarity checks."""

    __tablename__ = "document_fingerprints"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="RESTRICT"),
        unique=True,
        index=True,
        nullable=False,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patient_profiles.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    perceptual_hash: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    page_hashes_json: Mapped[Optional[list[str]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    report: Mapped["Report"] = relationship()
    patient: Mapped["PatientProfile"] = relationship()


class VerificationResult(Base):
    """Responsible verification outcome for an uploaded medical report."""

    __tablename__ = "verification_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    report_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="RESTRICT"),
        unique=True,
        index=True,
        nullable=False,
    )
    rule_version_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_rule_versions.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    verification_status: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    duplicate_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    inconsistency_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    modification_indicators: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    manual_review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="not_required", index=True
    )
    manual_review_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    report: Mapped["Report"] = relationship(back_populates="verification_result")
    rule_version: Mapped[Optional["VerificationRuleVersion"]] = relationship()
    reviewed_by_user: Mapped[Optional["User"]] = relationship()
    evidence_items: Mapped[list["VerificationEvidence"]] = relationship(
        back_populates="verification", cascade="all, delete-orphan"
    )


class VerificationEvidence(Base):
    """Individual structured check finding supporting a VerificationResult."""

    __tablename__ = "verification_evidence"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    verification_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("verification_results.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    check_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False, default="CHECK")
    check_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    finding: Mapped[str] = mapped_column(String(255), nullable=False)
    supporting_evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="info", index=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    recommended_action: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    verification: Mapped["VerificationResult"] = relationship(back_populates="evidence_items")


class ModelRegistry(Base):
    """Registry of ML models, versions, dataset provenance, and private artifact keys."""

    __tablename__ = "model_registry"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_name: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    model_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(128), nullable=False)
    dataset_source: Mapped[str] = mapped_column(String(255), nullable=False)
    dataset_license: Mapped[str] = mapped_column(String(128), nullable=False)
    artifact_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    feature_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    training_config_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="untrained", index=True)
    status_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    evaluations: Mapped[list["ModelEvaluation"]] = relationship(
        back_populates="model_entry", cascade="all, delete-orphan"
    )


class ModelEvaluation(Base):
    """Evaluated ML performance metrics stored per trained model version."""

    __tablename__ = "model_evaluations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_registry_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("model_registry.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    evaluation_dataset_version: Mapped[str] = mapped_column(String(128), nullable=False)
    split_strategy: Mapped[str] = mapped_column(String(128), nullable=False)
    metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    model_entry: Mapped["ModelRegistry"] = relationship(back_populates="evaluations")
