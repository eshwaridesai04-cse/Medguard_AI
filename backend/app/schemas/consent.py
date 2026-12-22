import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

VALID_CONSENT_SCOPES = {"read_reports", "read_measurements", "full"}
VALID_PERMITTED_ACTIONS = {"read"}


class ConsentGrantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorized_user_email: str = Field(..., min_length=5, max_length=255)
    access_scope: str = Field(default="read_reports")
    permitted_actions: str = Field(default="read")
    purpose: Optional[str] = Field(default="Family access", max_length=255)
    relationship_label: Optional[str] = Field(default=None, max_length=64)
    target_report_id: Optional[uuid.UUID] = None
    expires_in_hours: Optional[int] = Field(default=720, ge=1, le=8760)
    expires_at: Optional[datetime] = None

    @field_validator("authorized_user_email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned:
            raise ValueError("Valid email address is required.")
        return cleaned

    @field_validator("access_scope")
    @classmethod
    def validate_scope(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in VALID_CONSENT_SCOPES:
            raise ValueError(f"access_scope must be one of {sorted(VALID_CONSENT_SCOPES)}.")
        return cleaned

    @field_validator("permitted_actions")
    @classmethod
    def validate_actions(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if cleaned not in VALID_PERMITTED_ACTIONS:
            raise ValueError("Family consent permits read-only access ('read') only.")
        return cleaned


class ConsentRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    authorized_user_id: uuid.UUID
    purpose: Optional[str] = None
    access_scope: str
    permitted_actions: str = "read"
    relationship_label: Optional[str] = None
    target_report_id: Optional[uuid.UUID] = None
    granted_at: datetime
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    is_active: bool = True


class ConsentListResponse(BaseModel):
    granted_by_me: list[ConsentRecordResponse]
    shared_with_me: list[ConsentRecordResponse]


class ConsentRevokeResponse(BaseModel):
    revoked: bool
    consent_id: uuid.UUID
    revoked_at: datetime
