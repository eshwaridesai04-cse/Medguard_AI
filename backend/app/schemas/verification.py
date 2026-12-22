import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class VerificationEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    verification_id: uuid.UUID
    check_id: str
    check_type: str
    finding: str
    supporting_evidence: Optional[str] = None
    severity: str
    confidence: Optional[float] = None
    recommended_action: Optional[str] = None
    created_at: datetime


class VerificationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    report_id: uuid.UUID
    rule_version_id: Optional[uuid.UUID] = None
    verification_status: str
    duplicate_detected: bool
    inconsistency_detected: bool
    modification_indicators: Optional[dict[str, Any]] = None
    explanation: Optional[str] = None
    confidence: Optional[float] = None
    manual_review_status: str
    manual_review_notes: Optional[str] = None
    reviewed_by_user_id: Optional[uuid.UUID] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime
    evidence_items: list[VerificationEvidenceResponse] = Field(default_factory=list)


class VerifyReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trusted_reference_checksum: Optional[str] = Field(default=None, min_length=64, max_length=64)
    trusted_source_name: Optional[str] = Field(default=None, max_length=128)


class ManualReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_decision: str = Field(..., pattern="^(confirmed_valid|flagged_issue|needs_reupload)$")
    notes: str = Field(..., min_length=3, max_length=1000)


class ModelStatusItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    model_name: str
    model_type: str
    model_version: str
    dataset_version: str
    dataset_source: str
    dataset_license: str
    status: str
    status_reason: Optional[str] = None
    is_active: bool
    created_at: datetime


class ModelStatusListResponse(BaseModel):
    sklearn_runtime_available: bool
    dataset_available: bool
    dataset_status_reason: str
    models: list[ModelStatusItem]


class ModelEvaluationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    model_registry_id: uuid.UUID
    evaluation_dataset_version: str
    split_strategy: str
    metrics_json: dict[str, Any]
    notes: Optional[str] = None
    evaluated_at: datetime


class ModelEvaluationListResponse(BaseModel):
    evaluations: list[ModelEvaluationItem]
