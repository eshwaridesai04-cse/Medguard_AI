import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class ReportSecureResponse(BaseModel):
    """
    Safe medical report metadata response.
    Never exposes internal filesystem paths, encryption keys, nonces, or auth tags.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    original_filename: str
    file_checksum: str
    mime_type: str
    file_size: int
    encryption_algorithm: str
    processing_status: str
    verification_status: str
    report_category: str = "unknown"
    report_subtype: str = "unknown"
    classification_confidence: Optional[float] = None
    classification_method: Optional[str] = None
    classification_confirmed: bool = False
    report_date_text: Optional[str] = None
    uploaded_at: datetime
    access_type: str = "owner"  # owner | shared_consent


class ReportListResponse(BaseModel):
    reports: list[ReportSecureResponse]
    shared_reports: list[ReportSecureResponse]


class ReportDeleteResponse(BaseModel):
    deleted: bool
    report_id: uuid.UUID
    detail: str
