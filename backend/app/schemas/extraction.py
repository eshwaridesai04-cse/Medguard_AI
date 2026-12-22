import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ExtractedPagePreview(BaseModel):
    page_number: int
    source_mode: str
    text: str
    confidence: Optional[float] = None
    low_quality_image: bool = False
    orientation_rotated_deg: int = 0
    perspective_corrected: bool = False


class ReportClassificationDTO(BaseModel):
    category: str
    subtype: str
    category_label: str
    subtype_label: str
    confidence: float
    classification_method: str
    needs_user_confirmation: bool
    ambiguity_reason: Optional[str] = None
    evidence: list[str] = Field(default_factory=list)
    alternatives: list[dict[str, Any]] = Field(default_factory=list)
    ml_classifier_status: str = "pending_dataset"
    patient_confirmed: bool = False


class UpdateClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(..., min_length=2, max_length=48)
    subtype: Optional[str] = Field(default=None, max_length=64)


class ExtractedMeasurementDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    report_id: uuid.UUID
    test_name: str
    numerical_value: Optional[float] = None
    original_value_text: str
    unit: Optional[str] = None
    reference_min: Optional[float] = None
    reference_max: Optional[float] = None
    reference_range_text: Optional[str] = None
    measured_at: Optional[datetime] = None
    page_number: Optional[int] = None
    extraction_confidence: Optional[float] = None
    needs_manual_confirmation: bool
    patient_confirmed: bool
    confirmation_notes: Optional[str] = None
    created_at: datetime


class ReportExtractionDetailResponse(BaseModel):
    id: uuid.UUID
    report_id: uuid.UUID
    extraction_status: str
    ocr_engine: Optional[str] = None
    page_count: int
    average_confidence: Optional[float] = None
    error_message: Optional[str] = None
    extraction_timestamp: datetime
    warnings: list[str] = Field(default_factory=list)
    pages: list[ExtractedPagePreview] = Field(default_factory=list)
    measurements_count: int = 0
    classification: Optional[ReportClassificationDTO] = None
    structured_document: Optional[dict[str, Any]] = None


class ReportProcessResponse(BaseModel):
    report_id: uuid.UUID
    processing_status: str
    extraction: ReportExtractionDetailResponse
    measurements: list[ExtractedMeasurementDTO]


class MeasurementCorrectionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    measurement_id: uuid.UUID
    test_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    numerical_value: Optional[float] = None
    original_value_text: Optional[str] = Field(default=None, max_length=255)
    unit: Optional[str] = Field(default=None, max_length=64)
    reference_min: Optional[float] = None
    reference_max: Optional[float] = None
    reference_range_text: Optional[str] = Field(default=None, max_length=128)
    measured_at: Optional[datetime] = None
    patient_confirmed: bool = True
    confirmation_notes: Optional[str] = Field(default=None, max_length=255)


class ConfirmExtractionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmations: list[MeasurementCorrectionItem] = Field(..., min_length=1, max_length=100)


class ConfirmExtractionsResponse(BaseModel):
    report_id: uuid.UUID
    updated_count: int
    measurements: list[ExtractedMeasurementDTO]
